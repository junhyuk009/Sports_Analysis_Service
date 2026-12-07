"""Render 단일 포트: Streamlit + 팀 API + React 예측 UI."""
import os
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]  # 프로젝트 루트
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'src/frontend'))
port=os.getenv('PORT','10000')
os.environ.setdefault('API_BASE_URL',f'http://127.0.0.1:{port}/backend')
os.environ.setdefault('PREDICTION_UI_URL','/prediction')
os.environ.setdefault('LIVE_SCHEDULER_ENABLED','true')
os.environ.setdefault('STREAMLIT_BROWSER_GATHER_USAGE_STATS','false')

import streamlit as st
from fastapi import FastAPI
from starlette.routing import Mount,Route
from starlette.responses import JSONResponse,FileResponse
from starlette.staticfiles import StaticFiles
from src.backend.main import app as backend, lifespan as backend_lifespan
from src.backend.routers.prediction_model_router import prediction_model_app as model
from src.backend.routers.prediction_ui_router import ui_data,refresh,recent_ui,monthly_ranking,fixtures_for_day
from src.backend.core.prediction_settings import PREDICTION_UI_DIST

gateway=FastAPI()
import psycopg
from src.backend.core.exceptions import database_error
gateway.add_exception_handler(psycopg.Error, database_error)
from src.backend.routers.prediction_vote_router import saved_votes,vote,save_batch
gateway.get('/ui/votes')(saved_votes)
gateway.post('/ui/votes')(vote)
gateway.post('/ui/votes/batch')(save_batch)
gateway.get('/ui/data')(ui_data)
gateway.get('/ui/recent')(recent_ui)
gateway.get('/ui/monthly-ranking')(monthly_ranking)
gateway.get('/ui/fixtures')(fixtures_for_day)
gateway.post('/ui/refresh')(refresh)
gateway.mount('/model',model)

async def health(request):
    return JSONResponse({'status':'ready'})

async def prediction(request):
    return FileResponse(PREDICTION_UI_DIST/'index.html',headers={'Cache-Control':'no-store'})

app=st.App(ROOT/'src/frontend/app.py',lifespan=backend_lifespan,routes=[
    Route('/healthz',health),
    Mount('/backend',backend),
    Mount('/api',gateway),
    Mount('/prediction-assets',StaticFiles(directory=PREDICTION_UI_DIST)),
    Route('/prediction',prediction),
])
