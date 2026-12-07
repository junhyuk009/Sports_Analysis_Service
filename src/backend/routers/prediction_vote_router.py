"""Streamlit 로그인 세션을 전달받아 사용자 예측과 예상 점수를 저장."""
from datetime import datetime, timezone
import psycopg
from fastapi import APIRouter, Header, HTTPException
from src.backend.core.vote_token import identify
from src.backend.logic.prediction.model_store import bundle
from src.backend.logic.prediction.prediction_cache import cached_predict as predict
from src.backend.repositories.prediction_repository import settle_finished
from src.backend.schemas.prediction_schema import Vote, VoteBatch
from src.backend.services.goal_predict_service import canonical_team

prediction_vote_router=APIRouter(prefix='/api/ui/votes',tags=['승부 예측 투표'])
router=prediction_vote_router
LABELS={'HOME_WIN':'home_win','DRAW':'draw','AWAY_WIN':'away_win'}

def connect():
    from src.backend.database.db import _get_database_url
    try:url=_get_database_url()
    except ValueError:raise HTTPException(503,'DB 연결 설정이 필요합니다.')
    # Preserve DATABASE_URL SSL options, just like the existing team DB code.
    return psycopg.connect(url,connect_timeout=10)

@router.get('')
def saved_votes(authorization:str|None=Header(default=None)):
    user_id=identify(authorization)
    with connect() as c:
        settle_finished(c)
        rows=c.execute('SELECT match_external_id,predicted_result,points_earned,is_settled,is_correct FROM predictions WHERE user_id=%s',(user_id,)).fetchall()
    return {'votes':{mid:{'result':result,'points':points,'isSettled':settled,'isCorrect':correct} for mid,result,points,settled,correct in rows}}

def store_vote(c,user_id,body):
    row=c.execute('SELECT m.match_id,m.league_id,h.team_name_en,a.team_name_en,m.match_datetime,m.status FROM matches m JOIN teams h ON h.team_id=m.home_team_id JOIN teams a ON a.team_id=m.away_team_id WHERE m.match_id=%s FOR UPDATE OF m',(body.match_id,)).fetchone()
    if not row:raise HTTPException(404,'저장된 경기 정보를 찾을 수 없습니다. 경기 일정을 먼저 불러와주세요.')
    mid,league,home,away,kickoff,status=row
    if kickoff<=datetime.now(timezone.utc) or status not in ['SCHEDULED','NOT_STARTED','NS']:
        raise HTTPException(409,'경기가 시작되었거나 참여할 수 없는 상태입니다.')
    if not c.execute('SELECT 1 FROM users WHERE user_id=%s',(user_id,)).fetchone():
        raise HTTPException(401,'등록된 사용자가 아닙니다. 다시 로그인해주세요.')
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

@router.post('/batch')
def save_batch(body:VoteBatch,authorization:str|None=Header(default=None)):
    user_id=identify(authorization)
    if len({v.match_id for v in body.votes})!=len(body.votes):
        raise HTTPException(422,'동일 경기가 중복 선택되었습니다.')
    # 한 경기라도 마감됐거나 저장에 실패하면 전체 변경을 롤백합니다.
    with connect() as c:
        results=[store_vote(c,user_id,v) for v in sorted(body.votes,key=lambda v:v.match_id)]
    return {'votes':{r['match_id']:{'result':r['result'],'points':r['points'],'isSettled':False} for r in results}}
