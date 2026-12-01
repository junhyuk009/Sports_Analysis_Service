# main.py
# python -m uvicorn src.backend.main:app --reload
from fastapi import FastAPI
from src.backend.routers.perso_router import perso_router
from src.backend.routers.goal_router import goal_router

app = FastAPI(
    title='Sports Analysis API',
    version='1.0.0'
)

app.include_router(perso_router)
app.include_router(goal_router)










