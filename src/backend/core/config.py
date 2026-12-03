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
PREMIER_LEAGUE_ID = os.getenv('PREMIER_LEAGUE_ID', '')

# [추가] 순위표 캐시 시간(초) / 같은 기간 일정 재호출 최소 간격(초) - API 호출 횟수 절약
STANDINGS_CACHE_SECONDS = int(os.getenv('STANDINGS_CACHE_SECONDS', '600'))
FIXTURES_RESYNC_SECONDS = int(os.getenv('FIXTURES_RESYNC_SECONDS', '60'))

# [추가] 실시간 중계 스케줄러
LIVE_SCHEDULER_ENABLED = (os.getenv('LIVE_SCHEDULER_ENABLED') or 'true').lower() == 'true'  # false 면 스케줄러 끔
LIVE_POLL_SECONDS = int(os.getenv('LIVE_POLL_SECONDS') or '30')            # 경기 중 Goal API 조회 간격(초)
LIVE_WINDOW_BEFORE_MINUTES = int(os.getenv('LIVE_WINDOW_BEFORE_MINUTES') or '15')   # 킥오프 몇 분 전부터 조회
LIVE_WINDOW_AFTER_MINUTES = int(os.getenv('LIVE_WINDOW_AFTER_MINUTES') or '150')    # 킥오프 몇 분 후까지 조회
LIVE_KEEP_FINISHED_MINUTES = int(os.getenv('LIVE_KEEP_FINISHED_MINUTES') or '30')   # 종료 경기를 캐시에 남겨둘 시간
FIXTURES_SYNC_HOURS = int(os.getenv('FIXTURES_SYNC_HOURS') or '6')

# [추가] 경기별 선수 기록 수집 (선수 상세 - 최근 출전 기록)
MATCH_STATS_SYNC_MINUTES = int(os.getenv('MATCH_STATS_SYNC_MINUTES') or '30')    # 수집 작업 간격(분)
MATCH_STATS_PER_RUN = int(os.getenv('MATCH_STATS_PER_RUN') or '10')               # 한 번에 수집할 경기 수 (경기당 API 2번)
MATCH_STATS_LOOKBACK_DAYS = int(os.getenv('MATCH_STATS_LOOKBACK_DAYS') or '60')   # 며칠 전 경기까지 수집할지
MATCH_STATS_MAX_ATTEMPTS = int(os.getenv('MATCH_STATS_MAX_ATTEMPTS') or '6')      # 실패/라인업 없음 재시도 횟수         # 일정 자동 동기화 간격(시간)