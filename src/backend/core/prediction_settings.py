"""승부 예측 기능 공통 설정: 프로젝트 루트 기준 .env 로드와 경로 상수. 기존 환경변수를 덮어쓰지 않습니다."""
import os
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[3]
# React(Vite)로 빌드한 승부 예측 화면
PREDICTION_UI_DIST = PROJECT_ROOT / 'src/frontend/prediction-ui/dist'
load_dotenv(PROJECT_ROOT / '.env')
if not os.getenv('GOAL_API_KEY') and os.getenv('AI_API_KEY'):
    os.environ['GOAL_API_KEY'] = os.environ['AI_API_KEY']
