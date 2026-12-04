"""Return safe, actionable database errors without exposing connection secrets."""
import logging
import psycopg
from fastapi.responses import JSONResponse

async def database_error(request, exc):
    logging.getLogger(__name__).error('Prediction DB error: path=%s type=%s', request.url.path, type(exc).__name__)
    if isinstance(exc, (psycopg.errors.UndefinedColumn, psycopg.errors.UndefinedTable)):
        message = 'DB 테이블 또는 컬럼이 없습니다. 팀 프로젝트 SQL로 초기화한 DB인지 확인해주세요. 예측 저장에는 predictions.points_earned와 is_settled를 사용합니다.'
    else:
        message = 'DB 요청에 실패했습니다. DATABASE_URL, DB 접속 허용 IP와 서버 로그를 확인해주세요.'
    return JSONResponse(status_code=503, content={'detail': message})
