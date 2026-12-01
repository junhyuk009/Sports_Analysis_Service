from functools import lru_cache
from pathlib import Path
import os

import joblib
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from datetime import date as MatchDate
from .predictor import predict

app = FastAPI(title='EPL AI 승률 예측', description='학습된 모델로 홈승·무승부·원정승 확률을 제공합니다.')
MODEL = Path(os.getenv('MODEL_PATH', str(Path(__file__).resolve().parent/'artifacts/model.joblib')))


@lru_cache(maxsize=1)
def bundle():
    if not MODEL.exists():
        raise HTTPException(503, '학습 모델이 없습니다. 먼저 predictor.py train을 실행하세요.')
    return joblib.load(MODEL)


class Match(BaseModel):
    home_team: str = Field(min_length=1, examples=['Arsenal'])
    away_team: str = Field(min_length=1, examples=['Chelsea'])
    date: MatchDate = Field(description='학습 데이터 마지막 경기일 이후 날짜')
    player_context: dict[str, int | str | None] | None = Field(default=None, description='home/away_injured_count, suspended_count, missing_regular_starters, returning_starters 및 known_at')


@app.get('/health')
def health():
    return {'status': 'ready' if MODEL.exists() else 'not_trained'}


@app.get('/teams')
def teams():
    bundle.cache_clear()
    df = bundle()['history']
    return {'teams': sorted(set(df.home_team) | set(df.away_team)), 'history_through': str(df.date.max().date())}


@app.get('/metrics')
def metrics():
    bundle.cache_clear()
    return bundle()['report']


@app.post('/predict')
def prediction(match: Match):
    try:
        bundle.cache_clear()
        return predict(bundle(), match.home_team.strip(), match.away_team.strip(), match.date.isoformat(), match.player_context)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
