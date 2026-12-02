# main.py
# python -m uvicorn src.backend.main:app --reload
from fastapi import FastAPI
from src.backend.routers.perso_router import perso_router
from src.backend.routers.goal_router import goal_router
from src.backend.routers.ai_search_router import ai_search_router

app = FastAPI(
    title='Sports Analysis API',
    version='1.0.0'
)

app.include_router(perso_router)
app.include_router(goal_router)
app.include_router(ai_search_router)
from src.backend.prediction.api import app as prediction_model_api
from src.backend.prediction.team_contract import router as prediction_router

app.include_router(prediction_model_api.router, prefix='/api/v1/model', tags=['예측 모델'])
app.include_router(prediction_router, prefix='/api/v1')










