# league_logic.py
# 리그 일정 / 순위 로직
#
#  [일정] DB 우선, 필요할 때만 Goal API
#     1) DB(matches)에서 기간 내 경기 확인
#     2) 아래 경우에만 Goal API 호출 → DB 저장(insert_matches.sql)
#        - DB에 그 기간 경기가 없음
#        - 킥오프가 지났는데 아직 '종료'가 아닌 경기가 있음 (진행중 / 결과 미반영)
#        - refresh=True (강제 갱신)
#     3) 응답은 항상 DB 에서 읽어서 만든다 (teams 의 한글 이름/로고 붙임)
#
#  [순위] Goal API 직접 (rank_team) + 10분 메모리 캐시, 팀 한글 이름/로고만 DB
#
# 처음 데이터 넣기 (프로젝트 루트에서):
#   python -m src.backend.logic.league_logic

import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from src.backend.core.config import (
    STANDINGS_CACHE_SECONDS,
    FIXTURES_RESYNC_SECONDS
)
from src.backend.database import db
from src.backend.services import goal_service

KST = ZoneInfo('Asia/Seoul')
UTC = ZoneInfo('UTC')
MAX_RANGE_DAYS = 62  # 한 번에 조회 가능한 최대 기간

# 화면에 보여줄 한글 상태
STATUS_LABELS = {
    'SCHEDULED': '예정',
    'LIVE': '진행중',
    'FINISHED': '종료',
    'POSTPONED': '연기',
    'CANCELLED': '취소',
}

# Goal API 상태값 → DB 에 저장할 상태값 (대소문자 무시)
STATUS_MAP = {
    '': 'SCHEDULED', 'SCHEDULED': 'SCHEDULED', 'NOT STARTED': 'SCHEDULED', 'NS': 'SCHEDULED', 'TIMED': 'SCHEDULED',
    'LIVE': 'LIVE', 'IN_PLAY': 'LIVE', 'HALF TIME': 'LIVE', 'HALF_TIME': 'LIVE', 'HT': 'LIVE',
    'FINISHED': 'FINISHED', 'FT': 'FINISHED', 'FULL TIME': 'FINISHED', 'AWARDED': 'FINISHED',
    'AFTER ET': 'FINISHED', 'AFTER_ET': 'FINISHED', 'AET': 'FINISHED',
    'AFTER PEN.': 'FINISHED', 'AFTER PEN': 'FINISHED', 'AFTER_PEN': 'FINISHED',
    'POSTPONED': 'POSTPONED', 'SUSPENDED': 'POSTPONED',
    'CANCELLED': 'CANCELLED', 'CANCELED': 'CANCELLED', 'ABANDONED': 'CANCELLED',
}

# 다시 API 를 부를 필요가 없는 '끝난' 상태
DONE_STATUSES = {'FINISHED', 'POSTPONED', 'CANCELLED'}

# 같은 기간 일정을 짧은 시간에 반복 호출하지 않도록 마지막 호출 시각 저장
_last_sync = {}

# 순위 캐시 {'saved_at': time.time(), 'updated_at': datetime, 'rows': [...]}
_standings_cache = {}


# ======================================================================
# 작은 도우미 함수
# ======================================================================
def _pick(data, *keys):
    """keys 중 처음으로 값이 있는 것 반환 (API 필드 이름이 확실치 않을 때 사용)"""
    for key in keys:
        value = data.get(key)
        if value not in (None, ''):
            return value
    return None


def _to_int(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def normalize_status(raw_status):
    """'Finished', '45', 'Half Time' 같은 API 상태값 → SCHEDULED/LIVE/FINISHED/POSTPONED/CANCELLED"""
    status = str(raw_status or '').strip().upper()

    if status in STATUS_MAP:
        return STATUS_MAP[status]

    # "45", "90+2", "67'" 처럼 경기 분이 오면 진행중
    if status.replace("'", '').replace('+', '').isdigit():
        return 'LIVE'

    return status[:30]


def calc_result(status, home_score, away_score):
    """종료 경기만 결과 계산 (predictions 테이블과 같은 값)"""
    if status != 'FINISHED' or home_score is None or away_score is None:
        return None
    if home_score > away_score:
        return 'HOME_WIN'
    if home_score < away_score:
        return 'AWAY_WIN'
    return 'DRAW'


def split_score(score):
    """'2-1' → (2, 1)"""
    if not score or '-' not in score:
        return None, None
    home, away = score.split('-', 1)
    return _to_int(home), _to_int(away)


def team_info(team_id, db_team=None, fallback_name=None, fallback_image=None):
    """화면에 보낼 팀 정보 (한글 이름 우선)"""
    db_team = db_team or {}
    return {
        'team_id': team_id,
        'name': db_team.get('team_name_ko') or db_team.get('team_name_en') or fallback_name,
        'team_name_en': db_team.get('team_name_en') or fallback_name,
        'image': db_team.get('image') or fallback_image,
    }


# ======================================================================
# Goal API 경기 → matches 테이블 형식으로 변환
# ======================================================================
def convert_match(match, team_id_by_name, epl_id):
    """
    Goal API 경기 1건 → insert_matches.sql 파라미터용 dict
    team_id_by_name: {'Arsenal': '팀ID', ...}  (응답에 팀 ID 가 없을 때 이름으로 찾기)
    epl_id: EPL 리그 ID (goal_service.get_epl_id)
    """
    match_id = match.get('id')
    match_date = match.get('matchDate')
    match_time = match.get('matchTime') or '00:00'

    if not match_id or not match_date:
        return None

    # matchDate + matchTime 은 UTC (goal_service.team_fixtures 와 동일)
    try:
        if 'T' in str(match_date):
            match_datetime = datetime.fromisoformat(str(match_date).replace('Z', '+00:00'))
        else:
            match_datetime = datetime.strptime(f'{match_date} {match_time}', '%Y-%m-%d %H:%M')
    except ValueError:
        return None

    if match_datetime.tzinfo is None:
        match_datetime = match_datetime.replace(tzinfo=UTC)

    home_name = match.get('homeTeamName')
    away_name = match.get('awayTeamName')
    home_team_id = _pick(match, 'homeTeamId', 'homeTeamKey') or team_id_by_name.get(home_name)
    away_team_id = _pick(match, 'awayTeamId', 'awayTeamKey') or team_id_by_name.get(away_name)

    status = normalize_status(match.get('matchStatus'))
    home_score = _to_int(match.get('homeTeamScore'))
    away_score = _to_int(match.get('awayTeamScore'))

    # 경기 전에는 점수 저장 안 함
    score = None
    if status in ('LIVE', 'FINISHED') and home_score is not None and away_score is not None:
        score = f'{home_score}-{away_score}'

    return {
        'match_id': str(match_id),
        # 조회 방식(리그/팀별)과 상관없이 같은 값으로 저장해야 조회할 때 필터가 맞는다
        'league_id': epl_id,
        'home_team_id': str(home_team_id) if home_team_id else None,
        'away_team_id': str(away_team_id) if away_team_id else None,
        'result': calc_result(status, home_score, away_score),
        'score': score,
        'match_datetime': match_datetime,
        'status': status,
    }


# ======================================================================
# 일정: Goal API → DB 저장
# ======================================================================
async def sync_fixtures(date_from: date, date_to: date, force: bool = False) -> int:
    """
    date_from ~ date_to (한국 날짜) 경기를 Goal API 에서 받아 DB 에 저장
    return: 저장한 경기 수 (최근에 같은 기간을 받았으면 0)
    """
    key = (date_from, date_to)
    if not force and time.time() - _last_sync.get(key, 0) < FIXTURES_RESYNC_SECONDS:
        return 0
    _last_sync[key] = time.time()

    epl_id = await goal_service.get_epl_id()
    teams = db.select_teams()
    team_id_by_name = {team['team_name_en']: team['team_id'] for team in teams}

    # 한국 날짜 하루 = UTC 로는 전날 15시 ~ 당일 15시 → API 는 하루 앞부터 조회
    api_matches = await goal_service.league_fixtures(
        (date_from - timedelta(days=1)).isoformat(),
        date_to.isoformat(),
        team_ids=[team['team_id'] for team in teams]
    )

    matches = []
    for api_match in api_matches:
        converted = convert_match(api_match, team_id_by_name, epl_id)
        if converted:
            matches.append(converted)
        else:
            print(f'경기 데이터 누락으로 저장 제외: {api_match.get("id")}')

    saved = db.save_matches(matches)
    print(f'경기 데이터 {saved}개 저장 완료! ({date_from} ~ {date_to})')
    return saved


def _matches_in_range(epl_id, start, end):
    """DB 경기 중 EPL + 기간 내 경기만 (select_matches.sql 결과를 파이썬에서 필터)"""
    return [
        row for row in db.select_matches()
        if row['league_id'] == epl_id and start <= row['match_datetime'] < end
    ]


# ======================================================================
# 일정 조회 (라우터에서 호출)
# ======================================================================
async def get_fixtures(date_from=None, date_to=None, team_id=None, refresh=False) -> dict:
    today = datetime.now(KST).date()
    date_from = date_from or today - timedelta(days=7)
    date_to = date_to or today + timedelta(days=7)

    if date_from > date_to:
        raise HTTPException(400, '시작일은 종료일보다 이전이어야 합니다')
    if (date_to - date_from).days > MAX_RANGE_DAYS:
        raise HTTPException(400, f'조회 기간은 최대 {MAX_RANGE_DAYS}일입니다')

    # 한국 날짜 기준 [date_from 00:00, date_to 다음날 00:00)
    start = datetime.combine(date_from, datetime.min.time(), tzinfo=KST)
    end = datetime.combine(date_to + timedelta(days=1), datetime.min.time(), tzinfo=KST)
    now = datetime.now(timezone.utc)
    epl_id = await goal_service.get_epl_id()

    # 1) DB 상태 확인
    rows = _matches_in_range(epl_id, start, end)
    has_unfinished_past = any(
        row['match_datetime'] <= now and row['status'] not in DONE_STATUSES
        for row in rows
    )

    # 2) 필요할 때만 Goal API 호출
    is_stale = False
    if refresh or not rows or has_unfinished_past:
        try:
            await sync_fixtures(date_from, date_to, force=refresh)
            rows = _matches_in_range(epl_id, start, end)
        except HTTPException as error:
            if not rows:
                raise  # 보여줄 데이터가 아예 없으면 에러 그대로
            print(f'일정 API 호출 실패, DB 데이터로 응답: {error.detail}')
            is_stale = True

    # 3) 팀 필터 + 팀 이름/로고 붙이기
    if team_id:
        rows = [row for row in rows if team_id in (row['home_team_id'], row['away_team_id'])]

    teams = {team['team_id']: team for team in db.select_teams()}

    days = defaultdict(list)
    for row in sorted(rows, key=lambda r: r['match_datetime']):
        kickoff = row['match_datetime'].astimezone(KST)
        home_score, away_score = split_score(row['score'])

        days[kickoff.date().isoformat()].append({
            'match_id': row['match_id'],
            'kickoff': kickoff.isoformat(),
            'date': kickoff.strftime('%Y-%m-%d'),
            'time': kickoff.strftime('%H:%M'),
            'status': row['status'],
            'status_label': STATUS_LABELS.get(row['status'], row['status'] or '미정'),
            'home_team': team_info(row['home_team_id'], teams.get(row['home_team_id'])),
            'away_team': team_info(row['away_team_id'], teams.get(row['away_team_id'])),
            'home_score': home_score,
            'away_score': away_score,
            'result': row['result'],
        })

    return {
        'date_from': date_from.isoformat(),
        'date_to': date_to.isoformat(),
        'team_id': team_id,
        'count': sum(len(matches) for matches in days.values()),
        'is_stale': is_stale,  # True 면 API 실패로 이전에 저장된 데이터
        'days': [{'date': day, 'matches': matches} for day, matches in days.items()],
    }


# ======================================================================
# 순위 조회 (라우터에서 호출)
# ======================================================================
def convert_standing(rank):
    """
    Goal API 순위 1줄 → 화면용 dict
    teamId / teamName / overallLeaguePosition / overallLeaguePTS 는 goal_router 에서 확인된 필드,
    나머지(경기수/승/무/패/득실)는 후보 이름으로 찾는다 → 실제 응답 보고 정리
    """
    goals_for = _to_int(_pick(rank, 'overallLeagueGF', 'goalsFor'))
    goals_against = _to_int(_pick(rank, 'overallLeagueGA', 'goalsAgainst'))

    return {
        'position': _to_int(rank.get('overallLeaguePosition')),
        'team_id': str(rank.get('teamId')) if rank.get('teamId') else None,
        'team_name': rank.get('teamName'),
        'team_badge': _pick(rank, 'teamBadge', 'badge'),
        'played': _to_int(_pick(rank, 'overallLeaguePayed', 'overallLeaguePlayed', 'played')),
        'won': _to_int(_pick(rank, 'overallLeagueW', 'won')),
        'draw': _to_int(_pick(rank, 'overallLeagueD', 'draw')),
        'lost': _to_int(_pick(rank, 'overallLeagueL', 'lost')),
        'goals_for': goals_for,
        'goals_against': goals_against,
        'goal_difference': goals_for - goals_against if goals_for is not None and goals_against is not None else None,
        'points': _to_int(rank.get('overallLeaguePTS')),
    }


async def get_standings(my_team_id=None, refresh=False) -> dict:
    cache_alive = _standings_cache and time.time() - _standings_cache['saved_at'] < STANDINGS_CACHE_SECONDS

    if refresh or not cache_alive:
        try:
            ranking = await goal_service.rank_team()  # 기존 함수 재사용
            rows = [convert_standing(rank) for rank in ranking]
            rows = sorted([r for r in rows if r['position'] is not None], key=lambda r: r['position'])

            _standings_cache.update({
                'saved_at': time.time(),
                'updated_at': datetime.now(KST).isoformat(),
                'rows': rows,
            })
        except HTTPException:
            if not _standings_cache:
                raise
            print('순위 API 호출 실패, 이전 캐시로 응답')

    # DB 팀 정보 붙이기 (팀 ID → 없으면 영문 이름으로 매칭)
    db_teams = db.select_teams()
    by_id = {team['team_id']: team for team in db_teams}
    by_name = {(team['team_name_en'] or '').lower(): team for team in db_teams}

    result = []
    for row in _standings_cache['rows']:
        db_team = by_id.get(row['team_id']) or by_name.get((row['team_name'] or '').lower())
        team_id = db_team['team_id'] if db_team else row['team_id']

        result.append({
            **{k: v for k, v in row.items() if k not in ('team_id', 'team_name', 'team_badge')},
            'team': team_info(team_id, db_team, row['team_name'], row['team_badge']),
            'is_my_team': bool(my_team_id) and team_id == my_team_id,
        })

    return {
        'updated_at': _standings_cache['updated_at'],
        'rows': result,
    }



# ======================================================================
# [추가] 득점 / 도움 TOP 5 (라우터에서 호출)
#   Goal API top-scorers(골·도움 같이 옴, 10분 캐시) + DB 선수 한글 이름/사진, 팀 로고
# ======================================================================
# {'saved_at': time.time(), 'updated_at': str, 'rows': [...]}
_top_players_cache = {}


def _normalize_name(name):
    return ' '.join(str(name or '').lower().replace('.', ' ').split())


def convert_scorer(raw):
    """Goal API 득점 순위 1줄 → 공통 형식 (goals 가 문자열로 와서 숫자로 변환)"""
    return {
        'player_id': str(_pick(raw, 'playerId', 'playerKey', 'player_id') or '') or None,
        'player_name': raw.get('playerName'),
        'team_id': str(_pick(raw, 'teamId', 'teamKey') or '') or None,
        'team_name': raw.get('teamName'),
        'player_image': _pick(raw, 'playerImage', 'playerPhoto', 'image'),
        'goals': _to_int(raw.get('goals')) or 0,
        'assists': _to_int(raw.get('assists')) or 0,
    }


def _rank_rows(rows, key):
    """
    key 기준 내림차순 순위 (동점이면 같은 순위: 1, 2, 2, 4 ...)
    goals 순위 동점 → 도움 많은 순, assists 순위 동점 → 골 많은 순으로 표시
    """
    other = 'assists' if key == 'goals' else 'goals'
    rows = sorted(
        [row for row in rows if row[key] > 0],
        key=lambda r: (-r[key], -r[other], r['player_name'] or '')
    )

    ranked = []
    for index, row in enumerate(rows):
        if index > 0 and row[key] == rows[index - 1][key]:
            rank = ranked[-1]['rank']
        else:
            rank = index + 1
        ranked.append({**row, 'rank': rank})
    return ranked


def _last_name(name):
    tokens = _normalize_name(name).split()
    return tokens[-1] if tokens else ''


def _attach_player_info(row, players_by_id, players_by_name, players_by_team_last, teams_by_id, teams_by_name):
    """DB 의 한글 이름 / 사진 / 팀 로고 붙이기"""
    player = (
        players_by_id.get(row['player_id'])                              # 1) API 선수 ID
        or players_by_name.get(_normalize_name(row['player_name']))       # 2) 이름 그대로
        or players_by_team_last.get(                                      # 3) 팀 + 성 ('M. Salah' ↔ 'Mohamed Salah')
            ((row['team_name'] or '').lower(), _last_name(row['player_name'])))
        or {}
    )
    team = teams_by_id.get(row['team_id']) or teams_by_name.get((row['team_name'] or '').lower())
    team_id = team['team_id'] if team else row['team_id']

    return {
        'rank': row['rank'],
        'player_id': row['player_id'],
        'name': player.get('player_ko') or row['player_name'],   # 한글 이름 우선
        'name_en': row['player_name'],
        'position': player.get('position'),
        'image': player.get('image_url') or row['player_image'],
        'team': team_info(team_id, team, row['team_name']),
        'goals': row['goals'],
        'assists': row['assists'],
    }


async def get_top_players(limit=5, refresh=False) -> dict:
    cache_alive = _top_players_cache and time.time() - _top_players_cache['saved_at'] < STANDINGS_CACHE_SECONDS

    if refresh or not cache_alive:
        try:
            raw_rows = await goal_service.league_top_scorers(100)
            _top_players_cache.update({
                'saved_at': time.time(),
                'updated_at': datetime.now(KST).isoformat(),
                'rows': [convert_scorer(raw) for raw in raw_rows if raw.get('playerName')],
            })
        except HTTPException:
            if not _top_players_cache:
                raise
            print('득점 순위 API 호출 실패, 이전 캐시로 응답')

    rows = _top_players_cache['rows']

    # DB 정보 (선수: API ID → 영문 이름, 팀: ID → 영문 이름)
    players = db.select_players_for_ranking()
    players_by_id = {str(p['api_player_id']): p for p in players if p['api_player_id']}
    players_by_name = {}
    team_last_count = {}
    players_by_team_last = {}
    for p in players:
        for name in (p['api_player_name'], p['player_en']):
            if name:
                players_by_name.setdefault(_normalize_name(name), p)
        key = ((p['team'] or '').lower(), _last_name(p['player_en']))
        team_last_count[key] = team_last_count.get(key, 0) + 1
        players_by_team_last[key] = p
    # 같은 팀에 성이 같은 선수가 둘 이상이면 잘못 매칭될 수 있으니 제외
    players_by_team_last = {k: v for k, v in players_by_team_last.items() if team_last_count[k] == 1}

    teams = db.select_teams()
    teams_by_id = {team['team_id']: team for team in teams}
    teams_by_name = {(team['team_name_en'] or '').lower(): team for team in teams}

    def top(key):
        return [
            _attach_player_info(row, players_by_id, players_by_name, players_by_team_last, teams_by_id, teams_by_name)
            for row in _rank_rows(rows, key)[:limit]
        ]

    return {
        'updated_at': _top_players_cache['updated_at'],
        'goals': top('goals'),
        'assists': top('assists'),
        # 도움 순위는 Goal API 득점 순위 상위 100명 안에서 계산
        'note': '도움 순위는 득점 순위 상위 100명 기준입니다',
    }


# 직접 실행: 앞뒤 30일 일정 DB 적재
if __name__ == '__main__':
    import asyncio

    today = datetime.now(KST).date()
    asyncio.run(sync_fixtures(today - timedelta(days=30), today + timedelta(days=30), force=True))
