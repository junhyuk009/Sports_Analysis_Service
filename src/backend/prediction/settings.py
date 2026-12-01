"""프로젝트 루트를 기준으로 환경 설정. 기존 환경변수를 덮어쓰지 않습니다."""
import os
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(PROJECT_ROOT / '.env')
if not os.getenv('GOAL_API_KEY') and os.getenv('AI_API_KEY'):
    os.environ['GOAL_API_KEY'] = os.environ['AI_API_KEY']
