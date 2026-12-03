"""Streamlit 로그인 세션을 전달받아 사용자 예측과 예상 점수를 저장."""
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import time
from datetime import datetime, timezone
import psycopg
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field
from typing import Literal
from .api import bundle
from .predictor import predict
from .goal_api_predict_final import canonical_team

router=APIRouter(prefix='/api/ui/votes',tags=['승부 예측 투표'])
ROOT=Path(__file__).resolve().parents[3]
LABELS={'HOME_WIN':'home_win','DRAW':'draw','AWAY_WIN':'away_win'}

def session_secret():
    configured=os.getenv('VOTE_SESSION_SECRET')
    if configured:return configured.encode()
    path=ROOT/'.vote_session_secret'
    try:
        with path.open('xb') as f:f.write(secrets.token_bytes(32))
    except FileExistsError:pass
    return path.read_bytes()

def issue_ticket(user_id):
    payload=base64.urlsafe_b64encode(json.dumps({'user_id':str(user_id),'expires':int(time.time())+1800}).encode()).decode()
    signature=hmac.new(session_secret(),payload.encode(),hashlib.sha256).hexdigest()
    return payload+'.'+signature

def identify(authorization):
    try:
        token=authorization.removeprefix('Bearer ')
        payload,signature=token.split('.')
        if not hmac.compare_digest(signature,hmac.new(session_secret(),payload.encode(),hashlib.sha256).hexdigest()):raise ValueError()
        data=json.loads(base64.urlsafe_b64decode(payload))
        if data['expires']<=time.time():raise ValueError()
        from uuid import UUID
        return str(UUID(data['user_id']))
    except (AttributeError,ValueError,KeyError,TypeError):
        raise HTTPException(401,'로그인 후 투표해주세요. 로그인 상태가 만료되었다면 페이지를 새로고침해주세요.')

def connect():
    from src.backend.database.db import _get_database_url
    try:url=_get_database_url()
    except ValueError:raise HTTPException(503,'DB 연결 설정이 필요합니다.')
    # Preserve DATABASE_URL SSL options, just like the existing team DB code.
    return psycopg.connect(url,connect_timeout=10)

class Vote(BaseModel):
    match_id:str
    result:Literal['HOME_WIN','DRAW','AWAY_WIN']

@router.get('')
def saved_votes(authorization:str|None=Header(default=None)):
    user_id=identify(authorization)
    with connect() as c:
        from .settlement import settle_finished
        settle_finished(c)
        rows=c.execute('SELECT match_external_id,predicted_result,points_earned,is_settled FROM predictions WHERE user_id=%s',(user_id,)).fetchall()
    return {'votes':{mid:{'result':result,'points':points,'isSettled':settled} for mid,result,points,settled in rows}}

def store_vote(c,user_id,body):
    row=c.execute('SELECT m.match_id,m.league_id,h.team_name_en,a.team_name_en,m.match_datetime,m.status FROM matches m JOIN teams h ON h.team_id=m.home_team_id JOIN teams a ON a.team_id=m.away_team_id WHERE m.match_id=%s FOR UPDATE OF m',(body.match_id,)).fetchone()
    if not row:raise HTTPException(404,'저장된 경기 정보를 찾을 수 없습니다. 경기 일정을 먼저 불러와주세요.')
    mid,league,home,away,kickoff,status=row
    if kickoff<=datetime.now(timezone.utc) or status not in ['SCHEDULED','NOT_STARTED','NS']:
        raise HTTPException(409,'경기가 시작되었거나 참여할 수 없는 상태입니다.')
    if not c.execute('SELECT 1 FROM users WHERE user_id=%s',(user_id,)).fetchone():
        raise HTTPException(401,'등록된 사용자가 아닙니다. 다시 로그인해주세요.')
    bundle.cache_clear()
    result=predict(bundle(),canonical_team(home),canonical_team(away),kickoff.astimezone(timezone.utc).date().isoformat())
    points=result['points'][LABELS[body.result]]
    if points is None:raise HTTPException(422,'해당 결과의 포인트를 계산할 수 없습니다.')
    if kickoff<=datetime.now(timezone.utc):raise HTTPException(409,'경기가 시작되어 투표가 마감됐습니다.')
    saved=c.execute('''INSERT INTO predictions(user_id,match_external_id,league_external_id,home_team_name,away_team_name,match_datetime,predicted_result,points_earned)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT(user_id,match_external_id) DO UPDATE SET predicted_result=EXCLUDED.predicted_result,points_earned=EXCLUDED.points_earned
        WHERE predictions.is_settled=FALSE AND predictions.match_datetime>CURRENT_TIMESTAMP
        RETURNING prediction_id''',(user_id,mid,league,home,away,kickoff,body.result,points)).fetchone()
    if not saved:raise HTTPException(409,'이미 마감되거나 정산된 투표입니다.')
    return {'match_id':mid,'result':body.result,'points':points,'isSettled':False,'message':'투표와 예상 포인트를 저장했습니다.'}

@router.post('')
def vote(body:Vote,authorization:str|None=Header(default=None)):
    user_id=identify(authorization)
    with connect() as c:return store_vote(c,user_id,body)

class VoteBatch(BaseModel):
    votes:list[Vote]=Field(min_length=1,max_length=100)

@router.post('/batch')
def save_batch(body:VoteBatch,authorization:str|None=Header(default=None)):
    user_id=identify(authorization)
    if len({v.match_id for v in body.votes})!=len(body.votes):
        raise HTTPException(422,'동일 경기가 중복 선택되었습니다.')
    # 한 경기라도 마감됐거나 저장에 실패하면 전체 변경을 롤백합니다.
    with connect() as c:
        results=[store_vote(c,user_id,v) for v in sorted(body.votes,key=lambda v:v.match_id)]
    return {'votes':{r['match_id']:{'result':r['result'],'points':r['points'],'isSettled':False} for r in results}}
