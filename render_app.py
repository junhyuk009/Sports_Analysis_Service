"""Render 단일 포트: Streamlit + 팀 API + React 예측 UI."""
import os
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'src/frontend'))
port=os.getenv('PORT','10000')
os.environ.setdefault('API_BASE_URL',f'http://127.0.0.1:{port}/backend')
os.environ.setdefault('PREDICTION_UI_URL','/prediction')
os.environ.setdefault('LIVE_SCHEDULER_ENABLED','false')
os.environ.setdefault('STREAMLIT_BROWSER_GATHER_USAGE_STATS','false')

import streamlit as st
from fastapi import FastAPI
from starlette.routing import Mount,Route
from starlette.responses import JSONResponse,FileResponse
from starlette.staticfiles import StaticFiles
from src.backend.main import app as backend
from src.backend.prediction.api import app as model
from prediction_ui_server import ui_data,refresh,recent_ui,monthly_ranking

gateway=FastAPI()
import psycopg
from src.backend.prediction.errors import database_error
gateway.add_exception_handler(psycopg.Error, database_error)
from src.backend.prediction.voting import saved_votes,vote,save_batch
gateway.get('/ui/votes')(saved_votes)
gateway.post('/ui/votes')(vote)
gateway.post('/ui/votes/batch')(save_batch)
gateway.get('/ui/data')(ui_data)
gateway.get('/ui/recent')(recent_ui)
gateway.get('/ui/monthly-ranking')(monthly_ranking)
gateway.post('/ui/refresh')(refresh)
gateway.mount('/model',model)

async def health(request):
    return JSONResponse({'status':'ready'})

async def prediction(request):
    return FileResponse(ROOT/'prediction-ui/dist/index.html',headers={'Cache-Control':'no-store'})

app=st.App(ROOT/'src/frontend/app.py',routes=[
    Route('/healthz',health),
    Mount('/backend',backend),
    Mount('/api',gateway),
    Mount('/prediction-assets',StaticFiles(directory=ROOT/'prediction-ui/dist')),
    Route('/prediction',prediction),
])
