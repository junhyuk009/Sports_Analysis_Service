# live_logic.py
# 실시간 중계 로직 (스케줄러가 주기적으로 poll_live() 실행)
#
#  [흐름] 30초마다
#     1) 지금이 경기 시간대인지 DB 일정으로 확인 → 아니면 API 호출 없이 종료 (호출량 절약)
#     2) Goal API /fixtures/live 로 진행 중인 EPL 경기 목록 (1번)
#     3) 경기마다 상세 + 텍스트 중계 조회 (경기당 2번)
#     4) 이벤트 로그/텍스트 중계 → 메모리 캐시 (_live_cache)
#     5) 점수/상태가 바뀐 경기만 → DB matches 저장 (insert_matches.sql, 있으면 갱신)
#     6) 라이브 목록에서 빠진 경기 = 종료 → 최종 결과 DB 저장, 캐시에 30분 보관 후 삭제
#
#  [조회] 라우터는 캐시만 읽는다 → 접속자가 몇 명이든 Goal API 호출 수는 그대로

import time
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from src.backend.core.config import (
    LIVE_WINDOW_BEFORE_MINUTES,
    LIVE_WINDOW_AFTER_MINUTES,
    LIVE_KEEP_FINISHED_MINUTES,
)
from src.backend.database import db
from src.backend.services import goal_service
from src.backend.logic.league_logic import (
    KST,
    STATUS_LABELS,
    convert_match,
    split_score,
    team_info,
)

# 메모리 캐시 {match_id: 경기 정보 + 이벤트 로그 + 텍스트 중계}
_live_cache = {}

# 스케줄러 상태 (디버깅/화면 표시용)
_status = {
    'last_run': None,       # 마지막 실행 시각
    'last_result': None,    # 마지막 실행 결과 요약
    'last_error': None,     # 마지막 오류
    'api_calls': 0,         # 마지막 실행에서 Goal API 호출 수
    'total_api_calls': 0,   # 서버 시작 후 누적 호출 수
}

DONE_STATUSES = {'FINISHED', 'POSTPONED', 'CANCELLED'}


# ======================================================================
# 작은 도우미 함수
# ======================================================================
def _now():
    return datetime.now(timezone.utc)


def _minute_key(value):
    """'90+3' → 90.03, '45' → 45 (정렬용)"""
    text = str(value or '').replace("'", '').strip()
    if '+' in text:
        base, extra = text.split('+', 1)
        try:
            return int(base) + int(extra or 0) / 100
        except ValueError:
            return 0
    try:
        return float(text)
    except ValueError:
        return 0


def _minute_text(item):
    """화면 표시용 분: time 우선, 없으면 timeNum"""
    minute = item.get('time') or item.get('timeNum')
    return f"{minute}'" if minute not in (None, '') else ''


def _count_call(n=1):
    _status['api_calls'] += n
    _status['total_api_calls'] += n


# ======================================================================
# 이벤트 로그 만들기 (골 / 카드 / 교체 → 하나의 타임라인)
# ======================================================================
def build_timeline(events, cards, substitutions):
    """최신 이벤트가 위로 오도록 정렬된 리스트"""
    timeline = []

    # 골 (기존 goal_service.live_data 와 같은 필드)
    for event in events or []:
        scorer = event.get('homeScorer') or event.get('awayScorer')
        if not scorer:
            continue
        assist = event.get('homeAssist') or event.get('awayAssist')
        text = f'⚽ {scorer}'
        if assist:
            text += f' (도움: {assist})'
        if event.get('score'):
            text += f'  [{event["score"]}]'

        timeline.append({
            'type': 'GOAL',
            'minute': _minute_text(event),
            'team': 'HOME' if event.get('homeScorer') else 'AWAY',
            'text': text,
            '_sort': _minute_key(event.get('timeNum') or event.get('time')),
        })

    # 카드 (기존 goal_router.get_live_card 와 같은 필드)
    for card in cards or []:
        player = card.get('homeFault') or card.get('awayFault')
        if not player:
            continue
        card_type = str(card.get('card') or '').lower()
        icon = '🟥' if 'red' in card_type else '🟨'

        timeline.append({
            'type': 'CARD',
            'minute': _minute_text(card),
            'team': 'HOME' if card.get('homeFault') else 'AWAY',
            'text': f'{icon} {player}',
            '_sort': _minute_key(card.get('timeNum') or card.get('time')),
        })

    # 교체 (기존 goal_router.get_live_substitutions 와 같은 필드)
    for sub in substitutions or []:
        change = sub.get('substitution')
        if isinstance(change, dict):  # {'in': ..., 'out': ...} 형태 대비
            change = f"{change.get('in', '?')} ↔ {change.get('out', '?')}"
        if not change:
            continue

        timeline.append({
            'type': 'SUB',
            'minute': _minute_text(sub),
            'team': 'HOME' if str(sub.get('team', '')).lower() == 'home' else 'AWAY',
            'text': f'🔄 {change}',
            '_sort': _minute_key(sub.get('timeNum') or sub.get('time')),
        })

    timeline.sort(key=lambda item: item['_sort'], reverse=True)
    for item in timeline:
        item.pop('_sort')
    return timeline


def build_commentary(comments):
    """텍스트 중계 (최신이 위로)"""
    items = [
        {'minute': f"{c.get('time')}'" if c.get('time') else '', 'text': c.get('text'), 'state': c.get('state')}
        for c in comments or [] if c.get('text')
    ]
    items.sort(key=lambda item: _minute_key(item['minute']), reverse=True)
    return items


# ======================================================================
# 폴링 대상인지 판단 (API 호출량 절약)
# ======================================================================
def in_live_window():
    """DB 일정 기준: 킥오프 15분 전 ~ 150분 후 사이인 EPL 경기가 있으면 True"""
    now = _now()
    before = timedelta(minutes=LIVE_WINDOW_BEFORE_MINUTES)
    after = timedelta(minutes=LIVE_WINDOW_AFTER_MINUTES)

    for row in db.select_matches():
        if row['status'] in DONE_STATUSES:
            continue
        if row['match_datetime'] - before <= now <= row['match_datetime'] + after:
            return True
    return False


def _has_running_cache():
    return any(not entry['is_finished'] for entry in _live_cache.values())


def _evict_finished():
    """종료 후 LIVE_KEEP_FINISHED_MINUTES 지난 경기는 캐시에서 삭제"""
    limit = time.time() - LIVE_KEEP_FINISHED_MINUTES * 60
    for match_id in [k for k, v in _live_cache.items() if v['is_finished'] and v['finished_at'] < limit]:
        del _live_cache[match_id]


# ======================================================================
# 경기 1개 갱신
# ======================================================================
async def _load_match(raw, teams_by_id, team_id_by_name, epl_id):
    """
    Goal API 에서 경기 상세 + 텍스트 중계를 받아 캐시 항목을 만든다.
    return: (캐시 항목, DB 저장용 dict)
    """
    match_id = str(raw.get('id'))

    # 상세 (점수/상태/경기시간 + events/cards/substitutions)
    try:
        detail = await goal_service.fixture_detail(match_id)
        _count_call()
    except HTTPException:
        detail = {}
    data = {**raw, **detail}

    # 상세에 이벤트가 없으면 따로 조회
    if isinstance(data.get('events'), list):
        events = data.get('events')
        cards = data.get('cards') or []
        substitutions = data.get('substitutions') or []
    else:
        events = await goal_service.fixture_sub(match_id, 'events')
        cards = await goal_service.fixture_sub(match_id, 'cards')
        substitutions = await goal_service.fixture_sub(match_id, 'substitutions')
        _count_call(3)

    # 텍스트 중계 (실패해도 이벤트 로그는 보여줌)
    try:
        comments = await goal_service.fixture_sub(match_id, 'commentary')
        _count_call()
    except HTTPException:
        comments = _live_cache.get(match_id, {}).get('commentary_raw', [])

    db_match = convert_match(data, team_id_by_name, epl_id)
    if db_match is None:  # 시간 정보가 없으면 DB 저장은 건너뛰고 화면용만
        return None, None

    home_score, away_score = split_score(db_match['score'])
    home_id, away_id = db_match['home_team_id'], db_match['away_team_id']

    entry = {
        'match_id': match_id,
        'status': db_match['status'],
        'status_label': STATUS_LABELS.get(db_match['status'], db_match['status']),
        'minute': data.get('matchMinute') or '',     # "47", "45+", "Half Time" ...
        'period': data.get('matchPeriod'),           # FIRST_HALF / HALF_TIME / SECOND_HALF ...
        'kickoff': db_match['match_datetime'].astimezone(KST).isoformat(),
        'home_team': team_info(home_id, teams_by_id.get(home_id), data.get('homeTeamName')),
        'away_team': team_info(away_id, teams_by_id.get(away_id), data.get('awayTeamName')),
        'home_score': home_score,
        'away_score': away_score,
        'timeline': build_timeline(events, cards, substitutions),
        'commentary': build_commentary(comments),
        'commentary_raw': comments,
        'is_finished': db_match['status'] in DONE_STATUSES,
        'finished_at': None,
        'updated_at': datetime.now(KST).isoformat(),
    }
    return entry, db_match


def _changed(old, new_db_match):
    """점수/상태가 바뀌었으면 True (DB 저장 여부 판단)"""
    if old is None:
        return True
    old_score = None if old['home_score'] is None else f"{old['home_score']}-{old['away_score']}"
    return old['status'] != new_db_match['status'] or old_score != new_db_match['score']


# ======================================================================
# 스케줄러가 실행하는 함수
# ======================================================================
async def poll_live():
    _status['last_run'] = datetime.now(KST).isoformat()
    _status['api_calls'] = 0

    # 1) 경기 시간대가 아니고, 진행 중인 캐시도 없으면 → API 호출 없이 종료
    if not _has_running_cache() and not in_live_window():
        _evict_finished()
        _status['last_result'] = '경기 시간 아님 (API 호출 없음)'
        return

    try:
        # 2) 진행 중인 EPL 경기 목록
        live_list = await goal_service.epl_live_fixtures()
        _count_call()
        epl_id = await goal_service.get_epl_id()

        teams = db.select_teams()
        teams_by_id = {team['team_id']: team for team in teams}
        team_id_by_name = {team['team_name_en']: team['team_id'] for team in teams}

        to_save = []
        live_ids = set()

        # 3) 진행 중인 경기 갱신
        for raw in live_list:
            if not raw.get('id'):
                continue
            match_id = str(raw['id'])
            live_ids.add(match_id)

            entry, db_match = await _load_match(raw, teams_by_id, team_id_by_name, epl_id)
            if entry is None:
                continue

            if entry['is_finished']:
                entry['finished_at'] = _live_cache.get(match_id, {}).get('finished_at') or time.time()
            if _changed(_live_cache.get(match_id), db_match):
                to_save.append(db_match)
            _live_cache[match_id] = entry

        # 4) 라이브 목록에서 빠진 경기 → 종료 확인 후 최종 결과 저장
        for match_id, old in list(_live_cache.items()):
            if match_id in live_ids or old['is_finished']:
                continue

            entry, db_match = await _load_match({'id': match_id}, teams_by_id, team_id_by_name, epl_id)
            if entry is None:
                continue

            if entry['status'] == 'LIVE':  # 피드 일시 누락 → 다음 실행에서 다시 확인
                _live_cache[match_id] = entry
                continue

            entry['is_finished'] = True
            entry['finished_at'] = time.time()
            if _changed(old, db_match):
                to_save.append(db_match)
            _live_cache[match_id] = entry

        # 5) 바뀐 경기만 DB 저장
        saved = db.save_matches(to_save)

        _evict_finished()
        _status['last_error'] = None
        _status['last_result'] = f'진행 중 {len(live_ids)}경기, DB 저장 {saved}건'

    except Exception as error:  # 스케줄러가 멈추지 않도록 모든 오류를 기록만 한다
        detail = getattr(error, 'detail', None) or str(error)
        _status['last_error'] = f'{type(error).__name__}: {detail}'
        _status['last_result'] = '오류'
        print(f'[실시간 중계] 오류: {_status["last_error"]}')


# ======================================================================
# 라우터에서 호출 (캐시만 읽음 - Goal API 호출 없음)
# ======================================================================
def _summary(entry):
    """목록용 (이벤트/텍스트 중계 제외)"""
    return {k: v for k, v in entry.items() if k not in ('timeline', 'commentary', 'commentary_raw', 'finished_at')}


def _next_match():
    """진행 중인 경기가 없을 때 보여줄 다음 EPL 경기 (DB)"""
    now = _now()
    upcoming = [
        row for row in db.select_matches()
        if row['match_datetime'] > now and row['status'] not in DONE_STATUSES
    ]
    if not upcoming:
        return None

    row = min(upcoming, key=lambda r: r['match_datetime'])
    teams = {team['team_id']: team for team in db.select_teams()}
    return {
        'match_id': row['match_id'],
        'kickoff': row['match_datetime'].astimezone(KST).isoformat(),
        'home_team': team_info(row['home_team_id'], teams.get(row['home_team_id'])),
        'away_team': team_info(row['away_team_id'], teams.get(row['away_team_id'])),
    }


def get_live_matches():
    matches = sorted(_live_cache.values(), key=lambda e: (e['is_finished'], e['kickoff']))
    return {
        'matches': [_summary(entry) for entry in matches],
        'next_match': None if any(not m['is_finished'] for m in matches) else _next_match(),
        'last_run': _status['last_run'],
        'last_error': _status['last_error'],
    }


def get_live_match(match_id: str):
    entry = _live_cache.get(match_id)
    if entry is None:
        raise HTTPException(404, '중계 정보가 없습니다 (진행 중이거나 막 끝난 경기만 조회 가능)')
    return {k: v for k, v in entry.items() if k not in ('commentary_raw', 'finished_at')}


def get_status():
    return {
        **_status,
        'cached_matches': len(_live_cache),
        'in_live_window': in_live_window(),
    }
