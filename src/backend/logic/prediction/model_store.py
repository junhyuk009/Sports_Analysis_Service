"""학습된 승부 예측 모델(artifacts/model.joblib) 경로와 로더."""
from .model_cache import load_model, clear_models
from pathlib import Path
import os

from fastapi import HTTPException

# 모델 아티팩트(artifacts/)와 학습 데이터(data/)가 있는 폴더
PREDICTION_DIR = Path(__file__).resolve().parent
MODEL = Path(os.getenv('MODEL_PATH', str(PREDICTION_DIR/'artifacts/model.joblib')))


def bundle():
    if not MODEL.exists():
        raise HTTPException(503, '학습 모델이 없습니다. 먼저 predictor.py train을 실행하세요.')
    return load_model(MODEL)

bundle.cache_clear = clear_models
