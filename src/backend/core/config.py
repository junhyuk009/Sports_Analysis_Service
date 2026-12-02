# config.py
import os
from dotenv import load_dotenv

load_dotenv()

PERSO_BASE_URL = "https://api.perso.ai"
PERSO_MEDIA_URL = "https://portal-media.perso.ai"
PERSO_API_KEY = os.getenv("PERSO_API_KEY", '')
PERSO_SPACE_SEQ = int(os.getenv("PERSO_SPACE_SEQ", "0"))
GOAL_API_KEY = os.getenv('GOAL_API_KEY', '').strip()
GOAL_BASE_URL = "https://api.goal-api.com/v1"
GOAL_HEADERS = {"Authorization": f"Bearer {GOAL_API_KEY}"}
DATABASE_URL = os.getenv("DATABASE_URL")

# [추가] EPL 리그 ID (goal_service.team_fixtures 에 하드코딩돼 있던 값)
GOAL_EPL_LEAGUE_ID = os.getenv('GOAL_EPL_LEAGUE_ID', '')

# [추가] 순위표 캐시 시간(초) / 같은 기간 일정 재호출 최소 간격(초) - API 호출 횟수 절약
STANDINGS_CACHE_SECONDS = int(os.getenv('STANDINGS_CACHE_SECONDS', '600'))
FIXTURES_RESYNC_SECONDS = int(os.getenv('FIXTURES_RESYNC_SECONDS', '60'))