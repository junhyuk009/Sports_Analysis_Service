"""P8/B-07 팀 백엔드 연동 예측 API (/api/v1/prediction/...)."""
from datetime import datetime, timedelta
import time

import requests
from fastapi import APIRouter, HTTPException
from src.backend.services import prediction_service as service
from src.backend.schemas.prediction_schema import MatchId

prediction_router = APIRouter(prefix='/prediction', tags=['P8 팀 연동'])


@prediction_router.get('/matches')
def matches():
    """P8: 오늘·내일(KST) 자동 표시. 경기 없으면 빈 목록, 임의 날짜 대체 없음."""
    today=datetime.now(service.KST).date()
    try:
        rows=service.fixture_window(service.api_key(),today.isoformat(),int(time.time()//600))
    except requests.RequestException as exc:
        raise HTTPException(502,'경기 일정 조회에 실패했습니다.') from exc
    tomorrow=today+timedelta(days=1)
    return {'period_start':today.isoformat(),'period_end':tomorrow.isoformat(),'timezone':'Asia/Seoul',
            'points_policy':service.POINTS_POLICY,'matches':[{**r,'model_prediction':None,'model_status':'PENDING'}
              for r in rows if r['display_date'] in [today.isoformat(),tomorrow.isoformat()]]}


@prediction_router.post('/calculate')
def prediction(body:MatchId):
    try:
        return service.calculate(service.api_key(),body.match_external_id,service.goal.MODEL_PATH.stat().st_mtime_ns,int(time.time()//600))
    except requests.RequestException as exc:
        raise HTTPException(502,'Goal API 조회에 실패했습니다.') from exc
    except FileNotFoundError as exc:
        raise HTTPException(503,'모델 파일이 없습니다.') from exc
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc
