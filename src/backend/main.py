# main.py
# python -m uvicorn src.backend.main:app --reload
from contextlib import asynccontextmanager  # [추가]

from fastapi import FastAPI
import psycopg
from src.backend.prediction.errors import database_error
from src.backend.routers.perso_router import perso_router
from src.backend.routers.goal_router import goal_router
from src.backend.routers.live_router import live_router          # [추가]
from src.backend.routers.ai_search_router import ai_search_router
from src.backend.core.scheduler import start_scheduler, stop_scheduler  # [추가]

# [추가] 서버가 켜질 때 스케줄러 시작, 꺼질 때 종료
@asynccontextmanager
async def lifespan(app: FastAPI):
    start_scheduler()
    yield
    stop_scheduler()

app = FastAPI(
    title='Sports Analysis API',
    version='1.0.0',
    lifespan=lifespan  # [추가]
)

app.include_router(perso_router)
app.include_router(goal_router)
app.include_router(live_router)  # [추가]
app.include_router(ai_search_router)
from src.backend.prediction.api import app as prediction_model_api
from src.backend.prediction.team_contract import router as prediction_router

app.include_router(prediction_model_api.router, prefix='/api/v1/model', tags=['예측 모델'])
app.include_router(prediction_router, prefix='/api/v1')

# 로컬에서도 8000번 백엔드 하나로 React 예측 화면을 제공합니다.
from prediction_ui_server import app as prediction_ui_app, index as prediction_ui_index, ROOT
from fastapi.staticfiles import StaticFiles
app.include_router(prediction_ui_app.router)
app.add_exception_handler(psycopg.Error, database_error)
app.get('/prediction', include_in_schema=False)(prediction_ui_index)
if (ROOT/'prediction-ui/dist').exists():
    app.mount('/prediction-assets', StaticFiles(directory=ROOT/'prediction-ui/dist'), name='prediction-ui-assets')










