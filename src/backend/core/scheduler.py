# scheduler.py
# APScheduler 스케줄러 (FastAPI 서버가 켜질 때 시작, 꺼질 때 종료 → main.py lifespan)
#
# 설치: pip install "apscheduler>=3.10,<4"
#   (APScheduler 는 FastAPI 에 내장된 게 아니라 별도 라이브러리. 4.x 는 사용법이 달라서 3.x 고정)
#
# 등록된 작업
#   live_poll     : LIVE_POLL_SECONDS(30초)마다 실시간 중계 갱신 → logic/live_logic.poll_live
#   fixtures_sync : FIXTURES_SYNC_HOURS(6시간)마다 일정 동기화 → 라이브 시간대 판단에 필요
#   match_stats   : [추가] MATCH_STATS_SYNC_MINUTES(30분)마다 끝난 경기의 선수 기록 수집
#                   → logic/match_stats_logic.sync_pending_matches (선수 상세 - 최근 출전 기록)
#
# ⚠️ uvicorn 을 --workers 2 이상으로 띄우면 작업자마다 스케줄러가 따로 돌아서
#    API 호출이 배로 늘고 캐시도 따로 생긴다 → 워커 1개로 실행 (기본값)

from datetime import datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.backend.core.config import (
    LIVE_SCHEDULER_ENABLED,
    LIVE_POLL_SECONDS,
    FIXTURES_SYNC_HOURS,
    MATCH_STATS_SYNC_MINUTES,
)
from src.backend.logic import league_logic, live_logic, match_stats_logic

scheduler = AsyncIOScheduler(timezone='Asia/Seoul')


async def sync_fixtures_job():
    """어제 ~ 7일 뒤 일정을 DB 에 저장 (킥오프 시간이 바뀐 경기도 반영)"""
    today = datetime.now(league_logic.KST).date()
    try:
        await league_logic.sync_fixtures(today - timedelta(days=1), today + timedelta(days=50), force=True)
    except Exception as error:
        print(f'[일정 동기화] 오류: {getattr(error, "detail", error)}')


async def sync_match_stats_job():
    """[추가] 끝난 경기의 선수 기록 수집 (경기당 Goal API 2번, 한 번 수집한 경기는 다시 안 부름)"""
    try:
        await match_stats_logic.sync_pending_matches()
    except Exception as error:
        print(f'[선수 기록 수집] 오류: {getattr(error, "detail", error)}')


def start_scheduler():
    if not LIVE_SCHEDULER_ENABLED:
        print('[스케줄러] LIVE_SCHEDULER_ENABLED=false → 실행 안 함')
        return

    scheduler.add_job(
        live_logic.poll_live,
        'interval',
        seconds=LIVE_POLL_SECONDS,
        id='live_poll',
        max_instances=1,              # 이전 실행이 안 끝났으면 겹쳐서 실행하지 않음
        coalesce=True,                # 밀린 실행은 한 번으로 합침
        next_run_time=datetime.now() + timedelta(seconds=5),  # 서버 시작 5초 뒤 첫 실행
        replace_existing=True,
    )
    scheduler.add_job(
        sync_fixtures_job,
        'interval',
        hours=FIXTURES_SYNC_HOURS,
        id='fixtures_sync',
        max_instances=1,
        coalesce=True,
        next_run_time=datetime.now(),  # 서버 시작하자마자 한 번
        replace_existing=True,
    )
    scheduler.add_job(
        sync_match_stats_job,
        'interval',
        minutes=MATCH_STATS_SYNC_MINUTES,
        id='match_stats_sync',
        max_instances=1,
        coalesce=True,
        next_run_time=datetime.now() + timedelta(seconds=30),  # 일정 동기화가 먼저 끝나도록 30초 뒤
        replace_existing=True,
    )
    scheduler.start()
    print(
        f'[스케줄러] 시작: 실시간 {LIVE_POLL_SECONDS}초 / 일정 {FIXTURES_SYNC_HOURS}시간 / '
        f'선수 기록 {MATCH_STATS_SYNC_MINUTES}분 간격'
    )


def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown(wait=False)
        print('[스케줄러] 종료')
