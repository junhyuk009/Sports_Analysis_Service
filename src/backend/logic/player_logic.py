# player_logic.py
# 선수 상세 페이지용 프로필 + 시즌 통계
#
# 사용하는 Goal API
#   1) /players/{api_player_id}            → 프로필 + 시즌 통계 전체 (기본)
#   2) /teams/{team_id}/players            → 팀 선수 전원 (팀 내 순위 / 팀 내 최고값 계산용, 실패해도 무시)
#   3) /players/{api_player_id}/statistics → goals, assists, 카드만 (1번 실패 시 대체)
#
# Goal API 숫자 값은 전부 문자열("7", "7.27") 또는 null 로 옴 → 변환해서 사용
# ※ passesAccuracy 는 "성공 패스 수" (예: passes 298 / passesAccuracy 244)
#    → 패스 성공률(%) = passesAccuracy / passes * 100
#
# 같은 선수/팀은 10분 동안 메모리에 저장 (페이지 새로고침마다 API 호출 X)

import time

from fastapi import HTTPException

from src.backend.services import goal_service

CACHE_SECONDS = 600

_profile_cache = {}  # {api_player_id: {'saved_at': ..., 'data': {...}}}
_squad_cache = {}    # {team_id: {'saved_at': ..., 'data': [...]}}

# API type → DB position 약어
TYPE_TO_POSITION = {
    'goalkeepers': 'GK',
    'defenders': 'DF',
    'midfielders': 'MF',
    'forwards': 'FW',
}


def _to_int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _to_float(value):
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None


def _percent(part, total):
    """part / total * 100 (둘 중 하나라도 없으면 None)"""
    if part is None or not total:
        return None
    return round(part / total * 100, 1)


async def _cached(cache: dict, key: str, loader, refresh: bool):
    saved = cache.get(key)
    if saved and not refresh and time.time() - saved['saved_at'] < CACHE_SECONDS:
        return saved['data']
    data = await loader()
    cache[key] = {'saved_at': time.time(), 'data': data}
    return data


def convert_stats(raw: dict) -> dict:
    """Goal API 선수 데이터 → 화면용 통계 (없는 값은 None)"""
    passes = _to_int(raw.get('passes'))
    accurate_passes = _to_int(raw.get('passesAccuracy'))
    # 혹시 퍼센트(0~100)로 오는 경우도 대비: 성공 수가 전체보다 크면 비율로 계산하지 않음
    if accurate_passes is not None and passes and accurate_passes <= passes:
        pass_accuracy = _percent(accurate_passes, passes)
    else:
        pass_accuracy = None

    duels_total = _to_int(raw.get('duelsTotal'))
    duels_won = _to_int(raw.get('duelsWon'))
    dribble_attempts = _to_int(raw.get('dribbleAttempts'))
    dribbles = _to_int(raw.get('dribbleSucc'))

    return {
        'appearances': _to_int(raw.get('matchPlayed')),
        'minutes': _to_int(raw.get('minutes')),
        'goals': _to_int(raw.get('goals')),
        'assists': _to_int(raw.get('assists')),
        'rating': _to_float(raw.get('rating')),
        'yellow_cards': _to_int(raw.get('yellowCards')),
        'red_cards': _to_int(raw.get('redCards')),
        # 공격
        'shots': _to_int(raw.get('shotsTotal')),
        'key_passes': _to_int(raw.get('keyPasses')),
        'dribbles': dribbles,
        'dribble_attempts': dribble_attempts,
        'dribble_rate': _percent(dribbles, dribble_attempts),
        'crosses': _to_int(raw.get('crossesTotal')),
        # 패스
        'passes': passes,
        'accurate_passes': accurate_passes,
        'pass_accuracy': pass_accuracy,
        # 수비
        'tackles': _to_int(raw.get('tackles')),
        'interceptions': _to_int(raw.get('interceptions')),
        'clearances': _to_int(raw.get('clearances')),
        'blocks': _to_int(raw.get('blocks')),
        'duels_total': duels_total,
        'duels_won': duels_won,
        'duel_rate': _percent(duels_won, duels_total),
        'fouls': _to_int(raw.get('foulsCommitted')),
        # 골키퍼
        'saves': _to_int(raw.get('saves')),
        'goals_conceded': _to_int(raw.get('goalsConceded')),
    }


def convert_profile(raw: dict) -> dict:
    """Goal API 선수 데이터 → 프로필 보충 정보 (DB 에 없는 값)"""
    birthdate = raw.get('birthdate')  # 'YYYY-MM-DD'
    player_type = str(raw.get('type') or '').lower()
    return {
        'birthdate': birthdate.replace('-', '.') if birthdate else None,
        # 경기 데이터(라인업 playerKey, 득점자/카드/교체 ID)에서 쓰는 선수 키
        'api_key': str(raw.get('apiId')) if raw.get('apiId') else None,
        'age': _to_int(raw.get('age')),
        'image': raw.get('image'),
        'position': TYPE_TO_POSITION.get(player_type),
        'injured': str(raw.get('injured') or 'No').lower() == 'yes',
        'is_captain': bool(raw.get('isCaptain')),
        'updated_at': raw.get('updatedAt'),
    }


# 팀 내 순위 / 최고값을 계산할 항목
RANK_KEYS = [
    'goals', 'assists', 'rating', 'shots', 'key_passes', 'tackles',
    'interceptions', 'clearances', 'saves'
]
MAX_KEYS = [
    'minutes', 'shots', 'key_passes', 'dribbles', 'crosses', 'passes',
    'tackles', 'interceptions', 'clearances', 'blocks', 'saves'
]


def _team_compare(squad_raw: list, my_stats: dict):
    squad = [convert_stats(p) for p in squad_raw]

    def rank(key):
        mine = my_stats.get(key)
        if not mine:
            return None
        values = sorted((p[key] for p in squad if p.get(key) is not None), reverse=True)
        return values.index(mine) + 1 if mine in values else None

    def best(key):
        values = [p[key] for p in squad if p.get(key) is not None]
        return max(values) if values else None

    return (
        {key: rank(key) for key in RANK_KEYS},
        {key: best(key) for key in MAX_KEYS},
    )


async def get_player_stats(player: dict, refresh: bool = False) -> dict:
    """
    player: repository.get_player_detail() 결과 (DB row)
    반환: {'source', 'profile', 'stats', 'team_rank', 'team_max'}
    """
    result = {'source': None, 'profile': {}, 'stats': {}, 'team_rank': {}, 'team_max': {}}

    api_player_id = player.get('api_player_id')
    if not api_player_id:
        return result  # 외부 API 와 매칭 안 된 선수

    # 1) /players/{id} - 프로필 + 시즌 통계
    try:
        raw = await _cached(
            _profile_cache, api_player_id,
            lambda: goal_service.player_profile(api_player_id), refresh
        )
    except HTTPException as error:
        print(f'[선수 상세] /players/{api_player_id} 실패: {error.detail}')
        raw = {}

    if raw:
        result['source'] = 'player'
        result['profile'] = convert_profile(raw)
        result['stats'] = convert_stats(raw)
    else:
        # 3) 대체: /players/{id}/statistics (골/도움/카드만)
        try:
            raw = await goal_service.player_statistics(api_player_id)
        except HTTPException as error:
            print(f'[선수 상세] /players/{api_player_id}/statistics 실패: {error.detail}')
            return result
        result['source'] = 'statistics'
        result['stats'] = {
            'goals': _to_int(raw.get('goals')),
            'assists': _to_int(raw.get('assists')),
            'yellow_cards': _to_int(raw.get('yellowCards')),
            'red_cards': _to_int(raw.get('redCards')),
        }
        return result

    # 2) 팀 내 순위 / 최고값 - 실패해도 상세 정보는 그대로 반환
    team_id = player.get('team_id') or raw.get('teamId')
    if team_id:
        try:
            squad_raw = await _cached(
                _squad_cache, team_id,
                lambda: goal_service.team_players(team_id), refresh
            )
            if isinstance(squad_raw, list) and squad_raw:
                result['team_rank'], result['team_max'] = _team_compare(squad_raw, result['stats'])
        except HTTPException as error:
            print(f'[선수 상세] 팀 선수단 조회 실패 team_id={team_id}: {error.detail}')

    return result
