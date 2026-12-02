# live_router.py
# 실시간 중계 API - 메모리 캐시만 읽음 (Goal API 직접 호출 없음)
#
#   GET /api/v1/live/matches              진행 중(+막 끝난) EPL 경기 목록, 없으면 다음 경기
#   GET /api/v1/live/matches/{match_id}   경기 1개: 점수 + 이벤트 로그 + 텍스트 중계
#   GET /api/v1/live/status               스케줄러 상태 (디버깅용)
from fastapi import APIRouter

from src.backend.logic import live_logic

live_router = APIRouter(
    prefix='/api/v1/live',
    tags=['실시간 중계']
)


@live_router.get('/matches')
async def get_live_matches():
    return live_logic.get_live_matches()


@live_router.get('/matches/{match_id}')
async def get_live_match(match_id: str):
    return live_logic.get_live_match(match_id)


@live_router.get('/status')
async def get_live_status():
    return live_logic.get_status()
