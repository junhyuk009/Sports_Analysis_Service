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
from src.backend.core import config as _config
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

# 테스트용 강제 조회 (config 에 없으면 False)
LIVE_FORCE_POLL = getattr(_config, 'LIVE_FORCE_POLL', False)

# 교체 데이터 'A | B' 에서 앞쪽이 들어온 선수면 'in', 나간 선수면 'out', 모르면 None(↔ 로 표시)
#   실제 경기 하나로 확인 후 설정하세요
SUB_FIRST_IS = None


# ======================================================================
# 작은 도우미 함수
# ======================================================================
def _now():
    return datetime.now(timezone.utc)


def _minute_key(value):
    """'90+3' → 90.03, '45' → 45, '14:35'(분:초) → 14.58 (정렬용)"""
    text = str(value or '').replace("'", '').strip()
    if ':' in text:
        minute, second = text.split(':', 1)
        try:
            return int(minute) + int(second) / 60
        except ValueError:
            return 0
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
# [추가] 실시간 중계 피드 = 골/카드/교체 이벤트 + 텍스트 중계 (한 목록, 최신이 위)
# ======================================================================
# 텍스트 중계 문장 끝부분 → (라벨, 한글, 사소한 장면 여부)
# 위에서부터 먼저 맞는 것 사용 ('dangerous attack' 이 'attack' 보다 먼저)
COMMENT_RULES = [
    ('dangerous attack', '위협', '위험한 공격', False),
    ('attack', '공격', '공격', False),
    ('shot on target', '슈팅', '유효 슈팅', False),
    ('shot off target', '슈팅', '슈팅 (빗나감)', False),
    ('shot', '슈팅', '슈팅', False),
    ('corner kick', '코너킥', '코너킥', False),
    ('corner', '코너킥', '코너킥', False),
    ('free kick', '프리킥', '프리킥', False),
    ('penalty', '페널티', '페널티킥', False),
    ('offside', '오프사이드', '오프사이드', False),
    ('in possession', '점유', '볼 점유', True),
    ('goal kick', '골킥', '골킥', True),
    ('throw in', '스로인', '스로인', True),
    ('throw-in', '스로인', '스로인', True),
]
# 이벤트 목록과 겹치는 문장은 텍스트 중계에서 제외
COMMENT_SKIP = ('goal', 'yellow card', 'red card', 'substitution')


def _match_team(short_name, home, away):
    """'Manchester Utd' 같은 짧은 이름 → (HOME/AWAY, 화면 이름)"""
    first = (short_name or '').lower().split(' ')[0]
    for side, team in (('HOME', home), ('AWAY', away)):
        if first and first in (team.get('team_name_en') or '').lower():
            return side, team.get('name')
    return None, short_name


def _comment_minute(value):
    """'79:40'(분:초) → "80'" (축구 표기: 80번째 분), '45' → "45'" """
    text = str(value or '').strip()
    if not text:
        return ''
    if ':' in text:
        try:
            return f"{int(text.split(':')[0]) + 1}'"
        except ValueError:
            return text
    return f"{text}'"


def convert_comment(comment, home, away):
    text = str(comment.get('text') or '').strip()
    lower = text.lower()
    # 골/카드/교체는 이벤트 목록에 더 자세히 있으므로 중계 문장은 제외 ('Goal Newcastle', 'Newcastle goal' 등)
    if not text or lower.endswith(COMMENT_SKIP) or lower.startswith(COMMENT_SKIP):
        return None

    item = {'type': 'COMMENT', 'minute': _comment_minute(comment.get('time')),
            'team': None, 'label': '중계', 'title': text, 'detail': '', 'minor': False,
            '_sort': _minute_key(comment.get('time'))}

    for suffix, label, korean, minor in COMMENT_RULES:
        if lower.endswith(suffix):
            side, team_name = _match_team(text[:-len(suffix)].strip(), home, away)
            item.update(team=side, label=label, title=f'{team_name} {korean}'.strip(), minor=minor)
            break
    return item


def _sub_text(change):
    """교체 데이터 → 'A OUT · B IN' (순서를 모르면 'A ↔ B')"""
    if isinstance(change, dict):
        return f"{change.get('out', '?')} OUT · {change.get('in', '?')} IN"
    parts = [p.strip() for p in str(change).split('|')]
    if len(parts) != 2:
        return str(change)
    if SUB_FIRST_IS == 'in':
        return f'{parts[1]} OUT · {parts[0]} IN'
    if SUB_FIRST_IS == 'out':
        return f'{parts[0]} OUT · {parts[1]} IN'
    return f'{parts[0]} ↔ {parts[1]}'


def build_feed(events, cards, substitutions, comments, home, away):
    """
    return: (feed, home_scorers, away_scorers)
      feed 항목: {type, minute, team, label, title, detail, minor}
    """
    feed = []
    scorers = {'HOME': [], 'AWAY': []}
    team_name = {'HOME': home.get('name'), 'AWAY': away.get('name')}

    for event in events or []:
        scorer = event.get('homeScorer') or event.get('awayScorer')
        if not scorer:
            continue
        side = 'HOME' if event.get('homeScorer') else 'AWAY'
        assist = event.get('homeAssist') or event.get('awayAssist')
        minute = _minute_text(event)
        scorers[side].append(f'{scorer} {minute}'.strip())

        detail = [team_name[side]]
        if assist:
            detail.append(f'도움 {assist}')
        if event.get('score'):
            detail.append(str(event['score']).replace(' ', ''))
        feed.append({'type': 'GOAL', 'minute': minute, 'team': side, 'label': 'GOAL',
                     'title': f'골! {scorer}', 'detail': ' · '.join(d for d in detail if d), 'minor': False,
                     '_sort': _minute_key(event.get('timeNum') or event.get('time'))})

    for card in cards or []:
        player = card.get('homeFault') or card.get('awayFault')
        if not player:
            continue
        side = 'HOME' if card.get('homeFault') else 'AWAY'
        is_red = 'red' in str(card.get('card') or '').lower()
        feed.append({'type': 'CARD', 'minute': _minute_text(card), 'team': side,
                     'label': '퇴장' if is_red else '경고',
                     'title': f"{player}에게 {'레드' if is_red else '옐로'}카드",
                     'detail': team_name[side] or '', 'minor': False, 'red': is_red,
                     '_sort': _minute_key(card.get('timeNum') or card.get('time'))})

    for sub in substitutions or []:
        change = sub.get('substitution')
        if not change:
            continue
        side = 'HOME' if str(sub.get('team', '')).lower() == 'home' else 'AWAY'
        feed.append({'type': 'SUB', 'minute': _minute_text(sub), 'team': side, 'label': '교체',
                     'title': f'{team_name[side]} 선수 교체', 'detail': _sub_text(change), 'minor': False,
                     '_sort': _minute_key(sub.get('timeNum') or sub.get('time'))})

    for comment in comments or []:
        item = convert_comment(comment, home, away)
        if item:
            feed.append(item)

    # 같은 분이면 골 > 카드 > 교체 > 중계 순
    priority = {'GOAL': 3, 'CARD': 2, 'SUB': 1, 'COMMENT': 0}
    feed.sort(key=lambda item: (item['_sort'], priority[item['type']]), reverse=True)
    for item in feed:
        item.pop('_sort')
    return feed, scorers['HOME'], scorers['AWAY']


def build_lineup(side_data, formation):
    """
    라인업 1팀 → {'formation', 'players', 'rows', 'substitutes'}
      rows: 포메이션대로 나눈 줄 (공격수 줄이 맨 앞, 골키퍼 줄이 맨 뒤)
            포메이션을 알 수 없으면 None → 화면에서 명단만 표시
    """
    side_data = side_data if isinstance(side_data, dict) else {}
    players = [
        {
            'number': p.get('lineupNumber'),
            'name': p.get('lineupPlayer'),
            'position': p.get('playerPosition') or '',
            'order': _to_int(p.get('lineupPosition')),
        }
        for p in side_data.get('startingLineups') or [] if p.get('lineupPlayer')
    ]
    substitutes = [
        {'number': p.get('lineupNumber'), 'name': p.get('lineupPlayer')}
        for p in side_data.get('substitutes') or [] if isinstance(p, dict) and p.get('lineupPlayer')
    ]

    rows = None
    try:
        parts = [int(x) for x in str(formation or '').split('-')]
    except ValueError:
        parts = []

    # 포메이션 숫자 합 10 + 선발 11명 + 모두 순서값 있음 → 줄 나누기
    if parts and sum(parts) == 10 and len(players) == 11 and all(p['order'] is not None for p in players):
        ordered = sorted(players, key=lambda p: p['order'])
        rows = [ordered[:1]]   # 골키퍼
        index = 1
        for count in parts:
            rows.append(ordered[index:index + count])
            index += count
        rows.reverse()         # 공격수가 위

    return {
        'formation': formation if rows else (formation or None),
        'players': players,
        'rows': rows,
        'substitutes': substitutes,
    }


def _to_int(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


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

    # [추가] 라인업: 경기 중 바뀌지 않으므로 처음 한 번만 (비어 있으면 다음에 다시)
    lineups_raw = _live_cache.get(match_id, {}).get('lineups_raw') or {}
    if not lineups_raw:
        try:
            lineups_raw = await goal_service.fixture_lineups(match_id)
            _count_call()
        except HTTPException:
            lineups_raw = {}

    db_match = convert_match(data, team_id_by_name, epl_id)
    if db_match is None:  # 시간 정보가 없으면 DB 저장은 건너뛰고 화면용만
        return None, None

    home_score, away_score = split_score(db_match['score'])
    home_id, away_id = db_match['home_team_id'], db_match['away_team_id']
    home_team = team_info(home_id, teams_by_id.get(home_id), data.get('homeTeamName'))
    away_team = team_info(away_id, teams_by_id.get(away_id), data.get('awayTeamName'))

    feed, home_scorers, away_scorers = build_feed(events, cards, substitutions, comments, home_team, away_team)

    entry = {
        'match_id': match_id,
        'status': db_match['status'],
        'status_label': STATUS_LABELS.get(db_match['status'], db_match['status']),
        'minute': data.get('matchMinute') or '',     # "47", "45+", "Half Time" ...
        'period': data.get('matchPeriod'),           # FIRST_HALF / HALF_TIME / SECOND_HALF ...
        'kickoff': db_match['match_datetime'].astimezone(KST).isoformat(),
        'home_team': home_team,
        'away_team': away_team,
        'home_score': home_score,
        'away_score': away_score,
        # [추가] 점수판 정보
        'round': data.get('matchRound'),
        'stadium': data.get('matchStadium'),
        'home_scorers': home_scorers,
        'away_scorers': away_scorers,
        # [추가] 실시간 중계 피드 + 라인업
        'feed': feed,
        'lineups': {
            'home': build_lineup(lineups_raw.get('home'), data.get('homeTeamSystem')),
            'away': build_lineup(lineups_raw.get('away'), data.get('awayTeamSystem')),
        },
        'lineups_raw': lineups_raw,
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
    if not LIVE_FORCE_POLL and not _has_running_cache() and not in_live_window():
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
    return {k: v for k, v in entry.items()
            if k not in ('timeline', 'commentary', 'commentary_raw', 'feed', 'lineups', 'lineups_raw', 'finished_at')}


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
    return {k: v for k, v in entry.items() if k not in ('commentary_raw', 'lineups_raw', 'finished_at')}


def get_status():
    return {
        **_status,
        'cached_matches': len(_live_cache),
        'in_live_window': in_live_window(),
    }
