# match_stats_logic.py
# 경기별 선수 기록 수집(스케줄러) + 선수 최근 출전 기록 조회(선수 상세 페이지)
#
# [수집] 스케줄러가 MATCH_STATS_SYNC_MINUTES(30분)마다 실행 → sync_pending_matches()
#   1) DB matches 에서 끝났는데 아직 수집 안 한 경기 찾기 (match_player_sync 기준)
#   2) 경기마다 Goal API 2번
#        /fixtures/{id}          → events, cards, substitutions (+ playerKey 만 있는 라인업)
#        /fixtures/{id}/lineups  → 라인업 (playerId = players.api_player_id 포함)
#   3) 명단에 오른 양 팀 선수 전원의 기록을 match_player_stats 에 저장
#   → 한 경기는 딱 한 번만 호출 (EPL 1라운드 10경기 = 20번)
#
# [조회] 선수 상세 페이지 → get_recent_matches()
#   DB 만 읽음 (Goal API 호출 0번)
#
# 선수 키 연결 (Goal API)
#   라인업 playerKey == events 의 ...ScorerId / ...AssistId
#                    == cards 의 ...PlayerId
#                    == substitutions 의 substitutionPlayerId ("나간 선수 | 들어온 선수")
#   ID 가 비어 있으면 이름으로 한 번 더 찾음 (B. White ↔ Ben White)

import unicodedata
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from src.backend.core.config import (
    MATCH_STATS_LOOKBACK_DAYS,
    MATCH_STATS_MAX_ATTEMPTS,
    MATCH_STATS_PER_RUN,
)
from src.backend.repositories import repository as rep
from src.backend.services import goal_service

FULL_TIME = 90
_KST = ZoneInfo('Asia/Seoul')


# ----------------------------------------------------------------------
# 공통 도우미
# ----------------------------------------------------------------------
def _to_int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _minute(value):
    """'45+1' → 45, '61' → 61"""
    try:
        return int(str(value).split('+')[0].strip())
    except (TypeError, ValueError):
        return None


def _plain_name(name) -> str:
    """악센트 제거 + 소문자 (Ødegaard → odegaard, Gyökeres → gyokeres)"""
    text = str(name or '').replace('ø', 'o').replace('Ø', 'O')
    text = unicodedata.normalize('NFKD', text)
    text = ''.join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower().replace('.', ' ').strip()


def same_person(api_name, full_name) -> bool:
    """'B. White' 또는 'Ben White' 가 full_name 과 같은 선수인지"""
    a, b = _plain_name(api_name).split(), _plain_name(full_name).split()
    if not a or not b:
        return False
    if a == b:
        return True
    # 성이 같고 이름 첫 글자가 같으면 같은 선수로 봄
    return a[-1] == b[-1] and a[0][0] == b[0][0]


# ----------------------------------------------------------------------
# 경기 1개 → 선수별 기록 (양 팀 전원)
# ----------------------------------------------------------------------
def _lineup_entries(detail: dict, lineups: dict | None) -> list[dict]:
    """
    라인업을 [{side, type, player_key, api_player_id, name}, ...] 로 통일
    /fixtures/{id}/lineups 가 있으면 그걸 사용 (api_player_id 포함)
    없으면 /fixtures/{id} 안의 lineups (playerKey 만 있음)
    """
    entries = []

    if lineups and (lineups.get('home') or lineups.get('away')):
        for side in ('home', 'away'):
            side_data = lineups.get(side) or {}
            for group, kind in (('startingLineups', 'starting_lineups'), ('substitutes', 'substitutes')):
                for p in side_data.get(group) or []:
                    if isinstance(p, dict) and p.get('lineupPlayer'):
                        entries.append({
                            'side': side,
                            'type': p.get('type') or kind,
                            'player_key': p.get('playerKey'),
                            'api_player_id': p.get('playerId'),
                            'name': p.get('lineupPlayer'),
                        })
        return entries

    for p in detail.get('lineups') or []:
        if isinstance(p, dict) and p.get('lineupPlayer') and p.get('team') in ('home', 'away'):
            entries.append({
                'side': p.get('team'),
                'type': p.get('type'),
                'player_key': p.get('playerKey'),
                'api_player_id': p.get('playerId'),
                'name': p.get('lineupPlayer'),
            })
    return entries


def parse_fixture_players(detail: dict, lineups: dict | None = None) -> list[dict]:
    """경기 상세 → match_player_stats 저장용 행 목록"""
    match_id = str(detail.get('id'))
    team_by_side = {'home': detail.get('homeTeamId'), 'away': detail.get('awayTeamId')}

    rows = []
    for entry in _lineup_entries(detail, lineups):
        rows.append({
            'match_id': match_id,
            # playerKey 가 없으면 이름으로 키 생성 (PK 라서 비면 안 됨)
            'player_key': str(entry['player_key'] or f"name:{_plain_name(entry['name'])}"),
            'api_player_id': entry['api_player_id'],
            'player_name': entry['name'],
            'team_id': team_by_side[entry['side']],
            'side': entry['side'],
            'role': 'start' if entry['type'] == 'starting_lineups' else 'bench',
            'minutes': 0,
            'sub_in': None,
            'sub_out': None,
            'goals': 0,
            'assists': 0,
            'yellow_cards': 0,
            'red_cards': 0,
            '_red_minute': None,
        })

    def find(side, key, name):
        """같은 팀(side) 명단에서 선수 찾기: ID → 이름"""
        if not key and not name:
            return None
        candidates = [r for r in rows if r['side'] == side]
        if key:
            found = next((r for r in candidates if r['player_key'] == str(key)), None)
            if found:
                return found
        if name:
            return next((r for r in candidates if same_person(name, r['player_name'])), None)
        return None

    # 교체 ("나간 선수 | 들어온 선수", ID 도 같은 순서)
    for sub in detail.get('substitutions') or []:
        side = str(sub.get('team') or '').lower()
        if side not in team_by_side:
            continue
        names = [x.strip() for x in str(sub.get('substitution') or '').split('|')] + ['', '']
        ids = [x.strip() for x in str(sub.get('substitutionPlayerId') or '').split('|')] + ['', '']
        minute = _minute(sub.get('time'))

        out_row = find(side, ids[0], names[0])
        if out_row:
            out_row['sub_out'] = minute
        in_row = find(side, ids[1], names[1])
        if in_row:
            in_row['sub_in'] = minute
            if in_row['role'] == 'bench':
                in_row['role'] = 'sub_in'

    # 카드 ('red' 포함 → 퇴장(경고 누적 포함), 'yellow' 만 → 경고)
    for card in detail.get('cards') or []:
        for side in ('home', 'away'):
            row = find(side, card.get(f'{side}PlayerId'), card.get(f'{side}Fault'))
            if not row:
                continue
            text = str(card.get('card') or '').lower()
            if 'red' in text:
                row['red_cards'] += 1
                row['_red_minute'] = _minute(card.get('time'))
            elif 'yellow' in text:
                row['yellow_cards'] += 1

    # 득점 / 도움 (자책골 제외)
    for event in detail.get('events') or []:
        if 'own' in str(event.get('type') or '').lower():
            continue
        for side in ('home', 'away'):
            scorer = find(side, event.get(f'{side}ScorerId'), event.get(f'{side}Scorer'))
            if scorer:
                scorer['goals'] += 1
            assist = find(side, event.get(f'{side}AssistId'), event.get(f'{side}Assist'))
            if assist:
                assist['assists'] += 1

    # 출전 시간 (추정: 추가시간 제외 90분 기준)
    for row in rows:
        if row['role'] in ('start', 'sub_in'):
            start = 0 if row['role'] == 'start' else (row['sub_in'] or 0)
            ends = [m for m in (row['sub_out'], row['_red_minute']) if m is not None]
            end = min(ends) if ends else FULL_TIME
            row['minutes'] = max(end - start, 1)
        row.pop('_red_minute')

    return rows


# ----------------------------------------------------------------------
# 수집 (스케줄러 / 수동 실행)
# ----------------------------------------------------------------------
async def sync_match(match_id: str) -> str:
    """경기 1개 수집 → 상태 문자열 반환 (done / no_lineups / not_finished / failed)"""
    try:
        detail = await goal_service.fixture_detail(match_id)
    except HTTPException as error:
        await rep.mark_match_player_sync(match_id, 'failed', str(error.detail)[:300])
        return 'failed'

    if str(detail.get('matchStatus') or '').upper() != 'FINISHED':
        await rep.mark_match_player_sync(match_id, 'not_finished', detail.get('matchStatus'))
        return 'not_finished'

    # 라인업 (api_player_id 포함) - 실패하면 상세 안의 라인업으로 대체
    try:
        lineups = await goal_service.fixture_lineups(match_id)
    except HTTPException as error:
        print(f'[선수 기록 수집] 라인업 조회 실패 {match_id}: {error.detail}')
        lineups = None

    rows = parse_fixture_players(detail, lineups)
    if not rows:
        await rep.mark_match_player_sync(match_id, 'no_lineups', '라인업 데이터 없음')
        return 'no_lineups'

    await rep.save_match_player_stats(match_id, rows)
    return 'done'


async def sync_pending_matches(limit: int = MATCH_STATS_PER_RUN) -> dict:
    """아직 수집 안 한 종료 경기를 limit 개까지 수집"""
    match_ids = await rep.list_matches_to_sync_player_stats(
        MATCH_STATS_LOOKBACK_DAYS, MATCH_STATS_MAX_ATTEMPTS, limit
    )
    result = {}
    for match_id in match_ids:  # 순서대로 (API 동시 호출 X)
        result[match_id] = await sync_match(match_id)

    if result:
        done = sum(1 for status in result.values() if status == 'done')
        print(f'[선수 기록 수집] {len(result)}경기 시도 / {done}경기 저장')
    return result


# ----------------------------------------------------------------------
# 조회 (선수 상세 페이지) - DB 만 읽음
# ----------------------------------------------------------------------
def _find_player_row(stats_rows: list[dict], player: dict):
    """한 경기의 팀 선수 기록 중 이 선수 찾기: api_player_id → 이름"""
    api_player_id = player.get('api_player_id')
    if api_player_id:
        found = next((r for r in stats_rows if r.get('api_player_id') == api_player_id), None)
        if found:
            return found
    names = [player.get('player_en'), player.get('api_player_name')]
    return next(
        (r for r in stats_rows if any(same_person(r.get('player_name'), n) for n in names if n)),
        None
    )


def _will_sync(match: dict) -> bool:
    """스케줄러가 앞으로 수집할 경기인지 (아니면 '집계 중' 대신 '정보 없음')"""
    kickoff = match.get('match_datetime')
    if not kickoff or kickoff < datetime.now(timezone.utc) - timedelta(days=MATCH_STATS_LOOKBACK_DAYS):
        return False
    return (match.get('sync_attempts') or 0) < MATCH_STATS_MAX_ATTEMPTS


def _team_result(match: dict, is_home: bool):
    """matches.score('홈-원정') → (선수 팀 기준 'W/D/L', '내 점수-상대 점수')"""
    try:
        home, away = (int(x) for x in str(match.get('score') or '').split('-'))
    except ValueError:
        return None, None
    mine, theirs = (home, away) if is_home else (away, home)
    result = 'W' if mine > theirs else 'L' if mine < theirs else 'D'
    return result, f'{mine}-{theirs}'


async def get_recent_matches(player: dict, limit: int = 5) -> dict:
    """
    player: repository.get_player_detail() 결과 (DB row)
    반환: {'matches': [...]}
      role: start / sub_in / bench / not_in_squad(명단 제외) / unknown(라인업 없음) / pending(수집 전)
    """
    team_id = player.get('team_id')
    if not team_id:
        return {'matches': []}

    matches = await rep.list_team_recent_matches(team_id, limit)
    stats = await rep.list_match_player_stats([m['match_id'] for m in matches], team_id)
    teams = {t['team_id']: t for t in await rep.list_teams()}

    stats_by_match = {}
    for row in stats:
        stats_by_match.setdefault(row['match_id'], []).append(row)

    result = []
    for match in matches:
        is_home = match['home_team_id'] == team_id
        opponent = teams.get(match['away_team_id'] if is_home else match['home_team_id']) or {}
        team_result, score = _team_result(match, is_home)

        sync_status = match.get('sync_status')
        if sync_status == 'done':
            me = _find_player_row(stats_by_match.get(match['match_id'], []), player)
            record = dict(me) if me else {'role': 'not_in_squad'}
        elif sync_status == 'no_lineups' or not _will_sync(match):
            record = {'role': 'unknown'}  # 라인업 없음 / 수집 기간 밖 / 재시도 횟수 초과
        else:
            record = {'role': 'pending'}  # 아직 수집 전 (다음 스케줄러 실행 때 채워짐)

        kickoff = match['match_datetime']
        result.append({
            'match_id': match['match_id'],
            'date': kickoff.astimezone(_KST).strftime('%Y-%m-%d') if kickoff else None,
            'opponent': opponent.get('team_name_ko') or opponent.get('team_name_en'),
            'opponent_image': opponent.get('image'),
            'is_home': is_home,
            'result': team_result,
            'score': score,
            'role': record.get('role'),
            'minutes': record.get('minutes') or 0,
            'sub_in': record.get('sub_in'),
            'sub_out': record.get('sub_out'),
            'goals': record.get('goals') or 0,
            'assists': record.get('assists') or 0,
            'yellow_cards': record.get('yellow_cards') or 0,
            'red_cards': record.get('red_cards') or 0,
        })

    return {'matches': result}
