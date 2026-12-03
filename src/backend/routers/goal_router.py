# goal_router.py
# 팀 목록 -> 팀 id, 팀 이름, 설립년도, 이미지, 경기장. 도시
# 선수단
# 선수 프로필
# 경기 일정
# 팀 승점 및 순위
# python -m uvicorn src.backend.routers.goal_router:test_app --reload

import requests
from datetime import date  # [추가]
from fastapi import APIRouter, HTTPException, status, FastAPI
from pydantic import BaseModel, HttpUrl
from src.backend.services import goal_service
from src.backend.logic import league_logic  # [추가]
from src.backend.logic import player_logic  # [추가] 선수 상세 통계
from src.backend.logic import match_stats_logic  # [추가] 경기별 선수 기록
from src.backend.repositories import repository as rep # [추가]
from src.backend.core.config import GOAL_BASE_URL, GOAL_HEADERS

goal_router = APIRouter(
    prefix='/api/v1',
    tags=['Goal']
)

class Team(BaseModel):
    id: str
    name: str
    founded: str
    badge: str
    venueName: str
    venueCity: str

# 리그 아이디
@goal_router.get('/league_id')
async def get_league_id():
    return await goal_service.get_league()

# 팀 정보(id/이름/설립년도/이미지/경기장이름/경기장도시)
@goal_router.get('/team')
async def get_team_info():
    try:
        teams = await goal_service.get_epl()
    except:
        raise HTTPException(401, 'API 인증 키를 확인해주세요')

    result = []

    for data in teams:
        result.append({
            'id': data['id'],
            'name': data['name'],
            'founded': data['founded'],
            'badge': data['badge'],
            'venueName': data['venueName'],
            'venueCity': data['venueCity']
        })

    return teams

# 팀별 이름/id/순위/승점
@goal_router.get('/rank')
async def get_rank():
    try:
        ranking = await goal_service.rank_team()
    except:
        raise HTTPException(401, 'API인증 키를 확인해주세요')

    result = []

    for rank in ranking:
        result.append({
            'id': rank['id'],
            'teamId': rank['teamId'],
            'teamName': rank['teamName'],
            'overallLeaguePosition': rank['overallLeaguePosition'],
            'overallLeaguePTS': rank['overallLeaguePTS']
        })

    return result

# 일정
@goal_router.get('/all_match_date')
async def get_all_match_date():
    try:
        matches = await goal_service.team_fixtures()
    except:
        raise HTTPException(401, 'API 키를 확인해주세요')

    result = []

    for match in matches:
        result.append({
            'matchId': match['id'],
            # 프리미어 리그
            'leagueName': match['leagueName'],
            # 시즌
            'leagueYear': match['leagueYear'],
            # 날짜
            'matchDate': match['matchDate'],
            'matchTime': match['matchTime'],
            # 경기 (종료/예정/진행 중)
            'matchStatus': match['matchStatus'],
            # 홈팀 정보
            'homeTeam': match['homeTeamName'],
            'homeTeamScore': match['homeTeamScore'],
            'homeTeamSystem': match['homeTeamSystem'],
            # 원정 팀 정보
            'awayTeam': match['awayTeamName'],
            'awayTeamScore': match['awayTeamScore'],
            'awayTeamSystem': match['awayTeamSystem'],
            # 라운드
            'matchRound': match['matchRound'],
            # 경기장
            'matchStadium': match['matchStadium']
        })
    return result

# [추가] DB에서 팀 정보 불러오기
@goal_router.get('/team/db/{team_id}')
async def get_team_from_db(team_id: str):
    teams = await rep.list_teams()

    for team in teams:
        if team['team_id'] == team_id:
            return team

    raise HTTPException(
        status_code=404,
        detail='팀 정보를 찾을 수 없습니다.'
    )

# [추가] DB 팀별 선수단
@goal_router.get('/players/team/{team_id}')
async def get_players_by_team(team_id: str):
    return await rep.list_players_by_team(team_id)


# [추가] 포지션 약어 → 화면 표시용
POSITION_LABELS = {
    'GK': 'GOALKEEPER',
    'DF': 'DEFENDER',
    'MF': 'MIDFIELDER',
    'FW': 'FORWARD',
}

def _to_int(value):
    """DB 의 goals / assists 는 VARCHAR → 숫자로 변환 (없거나 이상하면 0)"""
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


# [추가] DB 선수 상세정보 (+ 소속팀 이름/로고)
# 예) /api/v1/players/123
@goal_router.get('/players/{player_id}')
async def get_player_detail(player_id: int):
    player = await rep.get_player_detail(player_id)
    if not player:
        raise HTTPException(404, '선수 정보를 찾을 수 없습니다.')

    team = next(
        (t for t in await rep.list_teams() if t.get('team_id') == player.get('team_id')),
        None
    ) or {}

    position = player.get('position') or ''

    return {
        'id': player['id'],
        'player_en': player.get('player_en'),
        'player_ko': player.get('player_ko'),
        'birth_year': player.get('birth_year'),
        'age': player.get('age'),
        'country': player.get('country'),
        'height_cm': player.get('height_cm'),
        'number': player.get('number'),
        'position': position,
        'position_label': POSITION_LABELS.get(position.upper(), position),
        'image_url': player.get('image_url'),
        'goals': _to_int(player.get('goals')),
        'assists': _to_int(player.get('assists')),
        # 외부 API 연결 정보 (통계 조회용)
        'api_player_id': player.get('api_player_id'),
        'match_status': player.get('match_status'),
        # 소속팀
        'team_id': player.get('team_id'),
        'team_en': team.get('team_name_en') or player.get('team'),
        'team_ko': team.get('team_name_ko') or player.get('team_ko'),
        'team_image': team.get('image'),
        'updated_at': player.get('updated_at'),
    }


# [추가] 선수 시즌 통계 - Goal API (팀 스쿼드 10분 캐시)
# 예) /api/v1/players/123/stats
# api_player_id 가 없는 선수(매칭 실패)는 stats 가 빈 dict 로 옴
@goal_router.get('/players/{player_id}/stats')
async def get_player_stats(player_id: int, refresh: bool = False):
    player = await rep.get_player_detail(player_id)
    if not player:
        raise HTTPException(404, '선수 정보를 찾을 수 없습니다.')

    result = await player_logic.get_player_stats(player, refresh)

    # 골/도움은 DB(top-scorers 동기화 값)와 API 중 큰 값 사용
    stats = result['stats']
    for key in ('goals', 'assists'):
        db_value = _to_int(player.get(key))
        if stats.get(key) is None or db_value > stats[key]:
            stats[key] = db_value

    return result


# [추가] 선수 최근 출전 기록 - DB(match_player_stats)만 읽음, Goal API 호출 없음
# 예) /api/v1/players/123/recent?limit=5
@goal_router.get('/players/{player_id}/recent')
async def get_player_recent(player_id: int, limit: int = 5):
    player = await rep.get_player_detail(player_id)
    if not player:
        raise HTTPException(404, '선수 정보를 찾을 수 없습니다.')

    return await match_stats_logic.get_recent_matches(player, min(max(limit, 1), 10))


# [추가] 경기별 선수 기록 수동 수집 (스케줄러를 기다리지 않고 바로 채울 때 / 개발용)
# 예) POST /api/v1/match_stats/sync?limit=10   → 아직 수집 안 한 경기 10개
@goal_router.post('/match_stats/sync')
async def sync_match_stats(limit: int = 10):
    return await match_stats_logic.sync_pending_matches(min(max(limit, 1), 50))


# 예) POST /api/v1/match_stats/sync/{match_id}  → 특정 경기 1개 (다시 수집도 가능)
@goal_router.post('/match_stats/sync/{match_id}')
async def sync_one_match_stats(match_id: str):
    return {'match_id': match_id, 'status': await match_stats_logic.sync_match(match_id)}


# [추가] 리그 일정 - DB 우선, 필요할 때만 Goal API 호출 후 DB 저장
# 예) /api/v1/fixtures?date_from=2026-12-01&date_to=2026-12-14&team_id=팀ID
@goal_router.get('/fixtures')
async def get_fixtures(
    date_from: date | None = None,   # 한국 날짜 (기본: 7일 전)
    date_to: date | None = None,     # 한국 날짜 (기본: 7일 후)
    team_id: str | None = None,      # 선택한 팀 경기만 (teams.team_id)
    refresh: bool = False            # True 면 Goal API 강제 재호출
):
    return await league_logic.get_fixtures(date_from, date_to, team_id, refresh)


# 종료 경기 상세 통계 + 득점 이벤트 조회
@goal_router.get('/fixtures/{match_id}/detail')
async def get_fixture_detail(match_id: str):
    detail = await goal_service.fixture_detail(match_id)
    statistics = await goal_service.fixture_statistics(match_id)

    if not detail:
        raise HTTPException(404, '경기 상세정보를 찾을 수 없습니다.')

    return {
        'detail': detail,
        'statistics': statistics
    }

# [추가] 리그 순위 - Goal API(10분 캐시) + DB 팀 한글 이름/로고
# 예) /api/v1/standings?my_team_id=팀ID  → 내 팀 is_my_team=true
@goal_router.get('/standings')
async def get_standings(
    my_team_id: str | None = None,
    refresh: bool = False
):
    return await league_logic.get_standings(my_team_id, refresh)

# [추가] 득점 / 도움 TOP N - Goal API(10분 캐시) + DB 선수 한글 이름/사진
# 예) /api/v1/top_players?limit=5
@goal_router.get('/top_players')
async def get_top_players(
    limit: int = 5,
    refresh: bool = False
):
    return await league_logic.get_top_players(min(max(limit, 1), 20), refresh)


## 실시간 경기
# epl 실시간 경기 이벤트 로그(홈팀, 원정팀 안나옴)
@goal_router.get('/live_match')
async def get_live_match():
    try:
        matches = await goal_service.live_data()
    except:
        raise HTTPException(404, 'EPL 경기 없음')
    return matches

# 실시간 경기 홈팀 라인업
@goal_router.get('/live_home_lineups')
async def get_live_home_lineups():
    try:
        lineups = await goal_service.live_lineups()
    except:
        raise HTTPException(404, '경기가 없습니다')

    results = []

    home_lineups = lineups[0]['homeTeam']

    for home_player in home_lineups:
        results.append({
            'lineupPlayer': home_player.get('lineupPlayer'),
            'lineupNumber': home_player.get('lineupNumber'),
            'lineupPosition': home_player.get('lineupPosition'),
            'team': home_player.get('team'),
            'playerPosition': home_player.get('playerPosition')
        })

    return results

# 실시간 경기 원정팀 라인업
@goal_router.get('/live_away_lineups')
async def get_live_away_lineups():
    try:
        lineups = await goal_service.live_lineups()
    except:
        raise HTTPException(404, '경기가 없습니다')

    results = []

    away_lineups = lineups[0]['awayTeam']

    for away_player in away_lineups:
        results.append({
            'lineupPlayer': away_player.get('lineupPlayer'),
            'lineupNumber': away_player.get('lineupNumber'),
            'lineupPosition': away_player.get('lineupPosition'),
            'team': away_player.get('team'),
            'playerPosition': away_player.get('playerPosition')
        })

    return results

# 라이브 경기 상세 정보
@goal_router.get('/live_match_info')
async def get_live_match_info():
    matches = await goal_service.live_match_info()

    results = []

    for match in matches:
        results.append({
            "fixtureId": match.get("id"),
            "leagueId": match.get("leagueId"),
            "status": match.get("matchStatus"),
            "minute": match.get("matchMinute"),

            "homeTeam": match.get("homeTeamName"),
            "awayTeam": match.get("awayTeamName"),
            "homeScore": match.get("homeTeamScore"),
            "awayScore": match.get("awayTeamScore"),

            "events": match.get("events", []),
            "cards": match.get("cards", []),
            "substitutions": match.get("substitutions", []),
            "lineups": match.get("lineups", []),
            "statistics": match.get("statistics", [])
        })

    return results

# 실시간 경기 통계
@goal_router.get('/live_statistics')
async def get_live_statistics():
    statistics = await goal_service.live_statistics()

    return statistics

# 실시간 경기 카드
@goal_router.get('/live_card')
async def get_live_card():
    cards = await goal_service.live_cards()

    results = []

    for card in cards:
        results.append({
            'time': card['time'],
            'card': card['card'],
            'homeFault': card['homeFault'],
            'awayFault': card['awayFault'],
            'scoreInfoTime': card['scoreInfoTime'],
            'timeNum': card['timeNum']
        })

    return results

# 실시간 경기 교체선수
@goal_router.get('/live_substitutions')
async def get_live_substitutions():
    substitutions = await goal_service.live_substitutions()

    results = []

    for subs in substitutions:
        results.append({
            'time': subs['time'],
            'substitution': subs['substitution'],
            'team': subs['team'],
            'timeNum': subs['timeNum']
        })

    return results

# 실시간 경기 텍스트 중계
@goal_router.get('/live_commentary')
async def get_live_commentary():
    comments = await goal_service.live_commentary()

    results = []

    for comment in comments:
        results.append({
            'time': comment.get('time'),
            'text': comment.get('text'),
            'state': comment.get('state')
        })

    return results