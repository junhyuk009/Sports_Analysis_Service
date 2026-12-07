"""React 승부 예측 화면(src/frontend/prediction-ui)과 화면용 API(/api/ui/..., /api/model/...)를 제공합니다.
main.py 에서 include_router(prediction_ui_router) 로 연결합니다."""
from datetime import datetime
from zoneinfo import ZoneInfo
import os
import psycopg
import requests
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from src.backend.core.prediction_settings import PREDICTION_UI_DIST
from src.backend.logic.prediction.model_store import bundle
from src.backend.services import goal_predict_service as goal
from src.backend.routers.prediction_model_router import prediction_model_app as model_api
from src.backend.routers.prediction_vote_router import prediction_vote_router

prediction_ui_router=APIRouter()
prediction_ui_router.include_router(model_api.router,prefix='/api/model')
prediction_ui_router.include_router(prediction_vote_router)
KO={'Liverpool':'리버풀','Sunderland':'선덜랜드','Chelsea':'첼시','Crystal Palace':'크리스털 팰리스','Man City':'맨시티','Leeds':'리즈','Hull':'헐 시티',"Nott'm Forest":'노팅엄','Arsenal':'아스널','Man United':'맨유','Tottenham':'토트넘','Everton':'에버턴','Fulham':'풀럼','Brighton':'브라이턴','Newcastle':'뉴캐슬','Aston Villa':'애스턴 빌라','Bournemouth':'본머스','Brentford':'브렌트퍼드','Wolves':'울버햄프턴','West Ham':'웨스트햄','Coventry':'코번트리'}

KO['Ipswich']='입스위치'

def db_data():
    from src.backend.database.db import _get_database_url
    try:url=_get_database_url()
    except ValueError:return [],[],{}
    with psycopg.connect(url,connect_timeout=8) as conn:
        rows=conn.execute('SELECT m.match_id,m.match_datetime,m.status,h.team_name_en,a.team_name_en,m.score FROM matches m LEFT JOIN teams h ON h.team_id=m.home_team_id LEFT JOIN teams a ON a.team_id=m.away_team_id ORDER BY m.match_datetime').fetchall()
        ranking=conn.execute('SELECT u.nickname,SUM(p.amount) FROM point_history p JOIN users u ON u.user_id=p.user_id GROUP BY u.user_id,u.nickname ORDER BY SUM(p.amount) DESC,u.nickname LIMIT 7').fetchall()
        badges={goal.canonical_team(n):{'image':image,'teamId':tid} for tid,n,image in conn.execute('SELECT team_id,team_name_en,image FROM teams')}
    fixtures=[]
    for mid,dt,status,home,away,score in rows:
        local=dt.astimezone(ZoneInfo('Asia/Seoul'))
        fixtures.append({'id':mid,'status':status,'score':score,'closed':dt<=datetime.now(dt.tzinfo) or status in ['FINISHED','LIVE','POSTPONED','CANCELLED'],'date':local.date().isoformat(),'time':local.strftime('%H:%M'),'homeName':goal.canonical_team(home or ''),'awayName':goal.canonical_team(away or ''),'venue':'','win':0,'draw':0})
    return fixtures,[[n,f'{int(p):,}'] for n,p in ranking],badges

@prediction_ui_router.get('/api/ui/data')
async def ui_data():
    b=bundle();history=b['history'];names=sorted(set(history.home_team)|set(history.away_team))
    from src.backend.logic.league_logic import get_fixtures
    from datetime import timedelta
    today=datetime.now(ZoneInfo('Asia/Seoul')).date()
    try:
        await get_fixtures(date_from=today-timedelta(days=2),date_to=today+timedelta(days=14),refresh=False)
    except (HTTPException,psycopg.Error):
        pass  # Existing DB fixtures remain available when upstream refresh fails.
    db_ok=True
    try: fixtures,ranking,badges=db_data()
    except psycopg.Error:fixtures,ranking,badges=[],[],{};db_ok=False
    positions={};records={}
    from src.backend.logic.league_logic import get_standings
    try:
        response=await get_standings(refresh=False)
        for row in response['rows']:
            name=goal.canonical_team(row['team']['team_name_en'] or '')
            positions[name]=row['position']
            records[name]={'won':row['won'],'drawn':row['draw'],'lost':row['lost']}
    except (HTTPException,psycopg.Error):
        pass
    team_base=os.getenv('TEAM_UI_URL','/' if os.getenv('RENDER') else 'http://127.0.0.1:8501/').rstrip('/')
    teams=[]
    for name in names:
        stats={'form':'—','goals':'—','conceded':'—','recentMatchCount':0,'recentMatches':[]}
        teams.append({'name':KO.get(name,name),'modelName':name,'color':'#204580','short':name[:3].upper(),'image':badges.get(name,{}).get('image',''),'detailsUrl':team_base+'/team?team_id='+str(badges.get(name,{}).get('teamId','')) if badges.get(name,{}).get('teamId') else None,'rank':positions.get(name),'record':records.get(name),**stats})
    return {'teams':teams,'fixtures':fixtures,'ranking':ranking,'historyThrough':str(history.date.max().date()),'dbAvailable':db_ok}

@prediction_ui_router.get('/api/ui/recent')
def recent_ui(home:str,away:str):
    from src.backend.logic.prediction.recent_form import recent_form
    names=set(bundle()['history'].home_team)|set(bundle()['history'].away_team)
    if home not in names or away not in names:raise HTTPException(422,'팀 이름을 확인해주세요.')
    key=(os.getenv('GOAL_API_KEY') or os.getenv('AI_API_KEY') or '').strip()
    if not key:raise HTTPException(503,'최신 경기 기록 조회를 위해 Goal API 키가 필요합니다.')
    try:return {'teams':recent_form(key,{home,away})}
    except (requests.RequestException,ValueError,KeyError,TypeError):
        raise HTTPException(502,'경기 상세 기록을 불러오지 못했습니다. 잠시 후 새로고침해주세요.')

@prediction_ui_router.post('/api/ui/refresh')
def refresh():
    from src.backend.services.prediction_service import fixture_window,api_key
    import time
    today=datetime.now(ZoneInfo('Asia/Seoul')).date()
    try:rows=fixture_window(api_key(),today.isoformat(),int(time.time()//600))
    except Exception:raise HTTPException(502,'일정을 불러오지 못했습니다. Goal API 설정을 확인해주세요.')
    # 목록에 표시한 실제 경기 ID를 투표 저장 시에도 DB에서 검증할 수 있게 보관합니다.
    if os.getenv('DATABASE_URL'):
        from src.backend.database.db import _get_database_url
        with psycopg.connect(_get_database_url(),connect_timeout=10) as conn:
            for r in rows:
                conn.execute('''INSERT INTO matches(match_id,league_id,home_team_id,away_team_id,match_datetime,status)
                    VALUES(%s,%s,%s,%s,%s,%s)
                    ON CONFLICT(match_id) DO UPDATE SET match_datetime=EXCLUDED.match_datetime,status=EXCLUDED.status''',
                    (r['match_external_id'],r['league_external_id'],r['home_team_id'],r['away_team_id'],r['match_datetime'],r['status']))
    return {'fixtures':[{'id':r['match_external_id'],'date':r['display_date'],'time':r['display_datetime'].split()[-1],'homeName':r['home_team_name'],'awayName':r['away_team_name'],'venue':'','win':0,'draw':0} for r in rows if not r['is_closed']]}

@prediction_ui_router.get('/')
def index():
    return FileResponse(PREDICTION_UI_DIST/'index.html',headers={'Cache-Control':'no-store'})

@prediction_ui_router.get('/api/ui/monthly-ranking')
def monthly_ranking():
    from src.backend.database.db import _get_database_url
    now=datetime.now(ZoneInfo('Asia/Seoul'))
    start=now.replace(day=1,hour=0,minute=0,second=0,microsecond=0)
    end=start.replace(year=start.year+1,month=1) if start.month==12 else start.replace(month=start.month+1)
    with psycopg.connect(_get_database_url(),connect_timeout=10) as conn:
        rows=conn.execute('''SELECT u.nickname,SUM(p.amount) FROM point_history p
            JOIN users u ON u.user_id=p.user_id WHERE p.created_at >= %s AND p.created_at < %s
            GROUP BY u.user_id,u.nickname ORDER BY SUM(p.amount) DESC,u.nickname LIMIT 7''',(start,end)).fetchall()
    return {'month':start.strftime('%Y-%m'),'ranking':[[name,f'{int(points):,}'] for name,points in rows]}

@prediction_ui_router.get('/api/ui/fixtures')
async def fixtures_for_day(date: str):
    from datetime import date as Date
    from src.backend.logic.league_logic import get_fixtures
    try:day=Date.fromisoformat(date)
    except ValueError:raise HTTPException(422,'Invalid date')
    await get_fixtures(date_from=day,date_to=day,refresh=False)
    fixtures,_,_=db_data()
    return {'fixtures':[row for row in fixtures if row['date']==date]}
