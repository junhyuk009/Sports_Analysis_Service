"""학습 모델 직접 조회 API (/health, /teams, /metrics, /predict).
main.py 에서 /api/v1/model, /api/model 로, render_app.py 에서 /api/model 로 연결합니다."""
from fastapi import FastAPI, HTTPException
from src.backend.logic.prediction import model_store
from src.backend.logic.prediction.model_store import bundle
from src.backend.logic.prediction.predictor import predict
from src.backend.schemas.prediction_schema import Match

prediction_model_app = FastAPI(title='EPL AI 승률 예측', description='학습된 모델로 홈승·무승부·원정승 확률을 제공합니다.')
app = prediction_model_app


@app.get('/health')
def health():
    return {'status': 'ready' if model_store.MODEL.exists() else 'not_trained'}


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
