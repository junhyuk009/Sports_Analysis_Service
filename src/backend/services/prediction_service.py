"""P8/B-07 팀 백엔드용 모델 어댑터(일정 정규화·예측 계산). 회원 저장·정산을 수행하지 않음.
라우트는 routers/prediction_router.py 에 있습니다."""
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import os
import time
from zoneinfo import ZoneInfo

import joblib
import pandas as pd
from fastapi import HTTPException
import requests
from src.backend.services import goal_predict_service as goal
from src.backend.logic.prediction.predictor import outcome_display

KST=ZoneInfo('Asia/Seoul')
RESULTS={'home_win':'HOME_WIN','draw':'DRAW','away_win':'AWAY_WIN'}
POINTS_POLICY='inverse_probability_half_up'


def pending_points():
    """확률 계산 전에는 결과별 포인트를 확정하지 않습니다."""
    return {label: None for label in RESULTS.values()}


def api_key():
    key=os.getenv('GOAL_API_KEY','').strip()
    if not key:
        raise HTTPException(503,'GOAL_API_KEY 설정이 필요합니다.')
    return key


def normalize_fixture(row):
    raw=row.get('kickoffUtc')
    if not raw:
        return None
    try:
        kickoff=datetime.fromisoformat(str(raw).replace('Z','+00:00'))
        if kickoff.tzinfo is None:
            return None
    except ValueError:
        return None
    local=kickoff.astimezone(KST)
    now=datetime.now(timezone.utc)
    status=str(row.get('matchStatus',''))
    closed=kickoff<=now or status in ['FINISHED','LIVE','IN_PLAY','POSTPONED','CANCELLED','CANCELED','ABANDONED'] or str(row.get('matchLive','0')).lower() in ['1','true']
    return {'match_external_id':str(row.get('id') or row.get('matchId') or ''),
            'league_external_id':str(row.get('leagueId') or goal.EPL_ID),
            'home_team_id':str(row.get('homeTeamId','')),'away_team_id':str(row.get('awayTeamId','')),
            'home_team_name':goal.canonical_team(row.get('homeTeamName','')),
            'away_team_name':goal.canonical_team(row.get('awayTeamName','')),
            'match_datetime':kickoff.astimezone(timezone.utc).isoformat(),
            'display_datetime':local.strftime('%m.%d(%a) %H:%M'),
            'display_date':local.date().isoformat(),'status':status,'is_closed':closed,
            'season':str(row.get('leagueYear') or ''),'reward_points':pending_points()}


@lru_cache(maxsize=8)
def fixture_window(key,today,bucket):
    start=datetime.fromisoformat(today).date()
    end=start+timedelta(days=14)
    rows=[]
    # API의 최신 날짜순 페이지에서 최대 14일 탐색 범위만 노출.
    for raw in goal.iter_fixtures(key):
        if str(raw.get('matchDate',''))[:10] < (start-timedelta(days=1)).isoformat():
            break
        item=normalize_fixture(raw)
        if item and start<=datetime.fromisoformat(item['display_date']).date()<end:
            rows.append(item)
    rows.sort(key=lambda r:r['match_datetime'])
    return rows


@lru_cache(maxsize=128)
def calculate(key,match_id,version,bucket):
    response=requests.get(f'https://api.goal-api.com/v1/fixtures/{match_id}',headers={'Authorization':f'Bearer {key}'},timeout=10)
    response.raise_for_status()
    payload=response.json()
    raw=payload.get('data') if isinstance(payload,dict) else None
    if isinstance(raw,list):
        raw=raw[0] if len(raw)==1 else None
    if not isinstance(raw,dict):
        raise ValueError('경기 상세 응답 형식이 올바르지 않습니다.')
    fixture=normalize_fixture(raw)
    if not fixture or fixture['league_external_id']!=goal.EPL_ID:
        raise ValueError('유효한 EPL 경기가 아닙니다.')
    if fixture['is_closed']:
        raise ValueError('시작·종료·연기·취소된 경기는 예측할 수 없습니다.')
    if fixture['match_external_id']!=match_id:
        raise ValueError('경기 ID가 일치하지 않습니다.')
    result=goal.predict_with_goal_api(fixture['home_team_id'],fixture['away_team_id'],fixture['home_team_name'],fixture['away_team_name'],str(raw.get('matchDate',''))[:10])
    probabilities={RESULTS[k]:v for k,v in result['probabilities'].items()}
    display=outcome_display(result['probabilities'])
    points={RESULTS[k]:v for k,v in display['points'].items()}
    return {**fixture,'predicted_result':max(probabilities,key=probabilities.get),
            'probabilities':probabilities,'percentages':{RESULTS[k]:v for k,v in display['percentages'].items()},
            'reward_points':points,'points_policy':POINTS_POLICY,'model_version':str(goal.MODEL_PATH.stat().st_mtime_ns),
            'generated_at':datetime.now(timezone.utc).isoformat(),'training_update':result['training_update']}

