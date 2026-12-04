"""GOAL API 최신 EPL 결과 + 기존 18개 피처 XGBoost 모델의 실전 예측.
모델·피처 계산은 src/backend/logic/prediction (predictor.py, artifacts/model.joblib) 을 사용합니다.
.env: GOAL_API_KEY=...
"""
import os                                                    # 환경변수 사용
from pathlib import Path                                     # 파일 경로 관리

import joblib                                                 # 기존 학습 모델 불러오기
import pandas as pd                                           # 경기 기록 정리
import requests                                              # GOAL API 요청
from dotenv import load_dotenv                               # .env 읽기

from src.backend.logic.prediction.predictor import build_features, outcome_display  # 기존 피처 계산식 재사용
from src.backend.logic.prediction.model_store import PREDICTION_DIR
from src.backend.logic.prediction.model_cache import load_model

ROOT = PREDICTION_DIR                                        # 모델·학습데이터 폴더 (logic/prediction)
EPL_ID = "cmr77dvkr005nrx06lp7rvp49"                       # GOAL API EPL 리그 ID
MODEL_PATH = ROOT / "artifacts" / "model.joblib"              # 기존 18개 피처 모델

# GOAL API의 팀명과 기존 football-data CSV 팀명 차이를 통일
TEAM_ALIASES = {
    "Manchester City": "Man City", "Man City": "Man City",
    "Manchester United": "Man United", "Manchester Utd": "Man United", "Man Utd": "Man United", "Man United": "Man United",
    "Nottingham Forest": "Nott'm Forest", "Nottingham": "Nott'm Forest", "Nott'm Forest": "Nott'm Forest",
    "Newcastle United": "Newcastle", "Newcastle": "Newcastle",
    "Wolverhampton Wanderers": "Wolves", "Wolverhampton": "Wolves", "Wolves": "Wolves",
    "West Ham United": "West Ham", "West Ham": "West Ham",
    "Tottenham Hotspur": "Tottenham", "Tottenham": "Tottenham",
    "Brighton & Hove Albion": "Brighton", "Brighton": "Brighton",
    "AFC Bournemouth": "Bournemouth", "Bournemouth": "Bournemouth",
    "Leeds United": "Leeds", "Leeds": "Leeds",
    "Leicester City": "Leicester", "Leicester": "Leicester",
    "Ipswich Town": "Ipswich", "Ipswich": "Ipswich",
    "Hull City": "Hull", "Hull": "Hull",
    "Sunderland AFC": "Sunderland", "Sunderland": "Sunderland",
    "Coventry City": "Coventry", "Coventry": "Coventry",
    "Arsenal FC": "Arsenal", "Arsenal": "Arsenal",
    "Liverpool FC": "Liverpool", "Liverpool": "Liverpool",
    "Chelsea FC": "Chelsea", "Chelsea": "Chelsea",
    "Everton FC": "Everton", "Everton": "Everton",
    "Aston Villa FC": "Aston Villa", "Aston Villa": "Aston Villa",
    "Crystal Palace FC": "Crystal Palace", "Crystal Palace": "Crystal Palace",
    "Fulham FC": "Fulham", "Fulham": "Fulham",
    "Brentford FC": "Brentford", "Brentford": "Brentford",
}


def canonical_team(name):                                    # API 팀명을 기존 CSV 팀명으로 변환
    name = str(name).strip()                                  # 양쪽 공백 제거
    return TEAM_ALIASES.get(name, name)                       # 별칭이 없으면 원래 이름 사용


from functools import lru_cache
import time


from src.backend.core.request_cache import RequestCache
_page_cache=RequestCache(ROOT/'data/api_cache.sqlite3')

def _get_page(path, api_key, offset):
    ttl=86400 if path.endswith('/fixtures') else 600
    def load():
        r=requests.get('https://api.goal-api.com/v1'+path,headers={'Authorization':f'Bearer {api_key}'},params={'limit':50,'offset':offset},timeout=20)
        r.raise_for_status()
        payload=r.json()
        if not isinstance(payload,dict) or not isinstance(payload.get('data'),list):
            raise ValueError('GOAL API response requires a data array')
        return payload
    return _page_cache.get(api_key+':'+path+':'+str(offset),ttl,load)


@lru_cache(maxsize=4)
def _league_results(api_key, since, bucket):
    matches=[];previous=None
    for offset in range(0,10000,50):
        payload=_get_page(f'/leagues/{EPL_ID}/results',api_key,offset)
        batch=payload['data']
        dates=[pd.to_datetime(m['matchDate'],utc=True).normalize() for m in batch]
        if dates and (dates!=sorted(dates,reverse=True) or (previous is not None and dates[0]>previous)):
            raise ValueError('League results must be sorted newest first')
        matches.extend(batch)
        if not batch or min(dates)<=pd.Timestamp(since) or not payload.get('pagination',{}).get('hasMore',False):
            return matches
        previous=dates[-1]
    raise ValueError('League results pagination exceeded safety limit')


def fetch_league_results(api_key, since):
    return _league_results(api_key,str(since),int(time.time()//600))


@lru_cache(maxsize=4)
def _fixtures(api_key,bucket):
    matches=[]
    for offset in range(0,10000,50):
        payload=_get_page(f'/leagues/{EPL_ID}/fixtures',api_key,offset)
        matches.extend(payload['data'])
        if not payload['data'] or not payload.get('pagination',{}).get('hasMore',False):
            return matches
    raise ValueError('Fixtures pagination exceeded safety limit')


def fetch_fixtures(api_key):
    return _fixtures(api_key,int(time.time()//600))


def iter_fixtures(api_key):
    for offset in range(0,10000,50):
        payload=_get_page(f'/leagues/{EPL_ID}/fixtures',api_key,offset)
        yield from payload['data']
        if not payload['data'] or not payload.get('pagination',{}).get('hasMore',False):
            return
    raise ValueError('Fixtures pagination exceeded safety limit')


def fetch_team_results(team_id, api_key, limit=50):          # 한 팀의 최근 경기 결과 요청
    url = f"https://api.goal-api.com/v1/teams/{team_id}/results"  # 팀별 결과 주소
    response = requests.get(                                 # HTTP 요청 실행
        url,                                                  # GOAL API URL
        headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},  # 인증
        params={"limit": limit, "offset": 0},                 # 최근 최대 50경기 조회
        timeout=20,                                           # 요청 제한 시간
    )
    response.raise_for_status()                               # API 오류면 즉시 중단
    payload = response.json()                                 # 응답을 딕셔너리로 변환
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("GOAL API 경기 결과 응답 형식이 예상과 다릅니다")
    print(f"팀 {team_id}: {len(payload['data'])}경기 조회")   # 조회 개수 표시
    return payload["data"]                                   # 경기 목록 반환


def convert_api_matches(matches, cutoff_day, known_teams):  # API 경기를 기존 이력 형식으로 변환
    records = {}                                              # 중복 경기 제거용 딕셔너리
    for match in matches:                                     # API 경기 하나씩 검사
        if match.get("leagueId") != EPL_ID:                   # EPL 이외 경기 제외
            continue
        if match.get("matchStatus") != "FINISHED":            # 종료 전 경기 제외
            continue
        home = canonical_team(match.get("homeTeamName", ""))   # 홈팀 이름 통일
        away = canonical_team(match.get("awayTeamName", ""))   # 원정팀 이름 통일
        if home not in known_teams or away not in known_teams:  # 모르는 팀은 추측하지 않음
            print("API 원본 팀명:", home, "/", away)  # API에서 가져온 팀명
            print("변환된 팀명:", TEAM_ALIASES.get(home, home),
                  "/", TEAM_ALIASES.get(away, away))  # 별칭 적용 결과
            print("기존 모델 팀명:", sorted(known_teams))  # CSV에 존재하는 팀명
            raise ValueError(f"기존 모델에 없는 팀명: {home} / {away}; TEAM_ALIASES 확인 필요")
        raw_home = match.get("homeTeamFtScore")               # 홈팀 최종 득점
        raw_away = match.get("awayTeamFtScore")               # 원정팀 최종 득점
        if raw_home is None or raw_away is None:              # 점수가 없는 경기는 제외
            continue
        day = pd.to_datetime(match["matchDate"], utc=True).normalize()  # 경기 날짜
        if day >= cutoff_day:                                 # 예측 당일 및 이후 경기 제외
            continue
        home_goals = int(raw_home)                             # 홈팀 점수 정수 변환
        away_goals = int(raw_away)                             # 원정팀 점수 정수 변환
        key = (day, home, away)                                # 중복 검사 키
        value = (home_goals, away_goals)                       # 중복 검사 점수
        if key in records and records[key] != value:          # API 결과가 충돌하면
            raise ValueError(f"동일 경기 점수 불일치: {key}")   # 잘못된 데이터 병합 방지
        records[key] = value                                  # 경기 저장

    rows = [                                                  # 기존 모델의 입력 열 형식
        {"date": day, "home_team": home, "away_team": away,
         "home_goals": scores[0], "away_goals": scores[1]}
        for (day, home, away), scores in records.items()      # 중복 제거된 경기 순회
    ]
    return pd.DataFrame(rows, columns=["date", "home_team", "away_team", "home_goals", "away_goals"])


def merge_history(history, api_history):                     # 기존 학습 이력에 최신 결과 추가
    if api_history.empty:                                     # 새로운 경기가 없다면
        return history.copy(), 0                              # 기존 이력 그대로 사용
    keys = ["date", "home_team", "away_team"]                 # 경기 중복 식별 기준
    existing = history.set_index(keys)                        # 기존 경기 검색용 인덱스
    fresh = []                                                # 실제 신규 경기 저장
    for _, match in api_history.iterrows():                   # API 경기 순회
        key = (match["date"], match["home_team"], match["away_team"])  # 경기 식별
        if key in existing.index:                             # 이미 CSV에 존재하면
            old = existing.loc[key]                           # 기존 결과 조회
            if int(old["home_goals"]) != int(match["home_goals"]) or int(old["away_goals"]) != int(match["away_goals"]):
                raise ValueError(f"기존 CSV와 API 점수가 다릅니다: {key}")
            continue                                          # 중복 경기 추가하지 않음
        fresh.append(match.to_dict())                         # 새로운 경기만 추가
    if not fresh:                                             # 신규 경기가 없으면
        return history.copy(), 0                              # 기존 이력 반환
    new_df = pd.DataFrame(fresh)                              # 신규 경기 데이터프레임
    combined = pd.concat([history, new_df], ignore_index=True)  # 기존 기록과 결합
    combined = combined.sort_values(keys).reset_index(drop=True)  # 날짜순 정렬
    return combined, len(new_df)                              # 전체 이력과 추가 개수 반환


@lru_cache(maxsize=128)
def _cached_prediction(home_id, away_id, home_name, away_name, match_date, model_version, bucket):
    """API 조회 -> 기존 이력 보강 -> 기존 18개 피처 -> 확률 예측."""
    # Environment loaded once by package configuration.
    load_dotenv(ROOT / ".env", override=False)                # 모델 폴더 .env (프로젝트 .env는 이미 로드됨)
    api_key = os.getenv("GOAL_API_KEY", "").strip()           # 인증키 확인
    if not api_key:                                           # 키가 없다면
        raise ValueError(".env에 GOAL_API_KEY를 입력하세요")    # 안내 오류
    if not MODEL_PATH.exists():                               # 기존 모델 파일 확인
        raise FileNotFoundError(f"학습된 모델이 없습니다: {MODEL_PATH}")

    bundle = load_model(MODEL_PATH)                           # 학습된 기존 모델 불러오기
    history = bundle["history"].copy()                        # 기존 학습 이력 가져오기
    features = bundle["features"]                             # 모델이 학습한 피처 순서
    if len(features) != 18:                                   # 기존 18개 모델인지 확인
        raise ValueError(f"18개 피처 모델이 아닙니다: {len(features)}개")

    home_name = canonical_team(home_name)                     # 홈팀 이름 통일
    away_name = canonical_team(away_name)                     # 원정팀 이름 통일
    known = set(history["home_team"]) | set(history["away_team"])  # 학습된 팀 목록
    if home_name not in known or away_name not in known:      # 팀명 검증
        raise ValueError(f"학습 이력에 없는 팀명: {home_name} / {away_name}")
    if home_name == away_name or home_id == away_id:          # 동일 팀 입력 방지
        raise ValueError("홈팀과 원정팀이 같으면 안 됩니다")

    day = pd.to_datetime(match_date, utc=True).normalize()    # 예측 경기 날짜
    last_training_day = history["date"].max().normalize()    # 학습 이력 마지막 날짜
    if day <= last_training_day:                              # 과거 날짜 역예측 금지
        raise ValueError(f"예측일은 {last_training_day.date()} 이후여야 합니다")

    print(f"\n대상 경기: {home_name} vs {away_name} / {day.date()}")  # 경기 안내
    league_matches = fetch_league_results(api_key, last_training_day)
    api_history = convert_api_matches(league_matches, day, known)
    combined, added = merge_history(history, api_history)     # 기존 데이터에 신규 결과 추가
    print(f"기존 경기: {len(history)}개 / 신규 경기: {added}개")  # 데이터 현황

    from src.backend.logic.prediction.auto_update import update_model
    update_status = update_model(ROOT, combined)
    if update_status['updated']:
        bundle = load_model(MODEL_PATH)
        combined = bundle['history']
    fixture = pd.DataFrame([{                                 # 예측 대상 경기 1개 생성
        "date": day, "home_team": home_name, "away_team": away_name
    }])
    all_features = build_features(                             # 기존 predictor.py 계산식 호출
        combined, fixtures=fixture, schedule=bundle.get("schedule")  # 경기 이전 기록만 사용
    )
    x = all_features[features]                                # 모델 학습 피처 18개만 추출
    probabilities = bundle["model"].predict_proba(x)[0]      # 학습된 모델로 확률 계산
    by_class = dict(zip(bundle["model"].classes_, map(float, probabilities)))  # H/D/A 매핑
    result = {                                                # 사용자에게 보여줄 결과
        "home_win": by_class["H"], "draw": by_class["D"], "away_win": by_class["A"]
    }
    display = outcome_display(result)                         # 기존 프로젝트 포인트 계산
    labels = {"H": "홈승", "D": "무승부", "A": "원정승"}      # 예측 결과 한글 표시
    winner = labels[max(by_class, key=by_class.get)]          # 확률 최대 결과

    print("\n========== 기존 18개 피처 ==========")        # 피처 출력 제목
    for feature, value in x.iloc[0].items():                  # 모델 입력값 하나씩 표시
        print(f"{feature}: {value}")                          # 이름과 계산값
    print("\n========== 승부예측 결과 ==========")         # 결과 출력 제목
    print("예측:", winner)                                    # 가장 유력한 결과
    print(f"홈승: {result['home_win']:.2%}")                    # 홈승 확률
    print(f"무승부: {result['draw']:.2%}")                      # 무승부 확률
    print(f"원정승: {result['away_win']:.2%}")                  # 원정승 확률
    print("리워드 포인트:", display["points"])               # 기존 포인트 계산
    print("모델:", bundle["report"]["selected_model"])     # 모델 종류
    print("학습 이력 마지막 날짜:", last_training_day.date())  # 원본 모델 기준
    return {"prediction": winner, "probabilities": result, **display, "features": x.iloc[0].to_dict(), "new_matches": added, "training_update": update_status, "history_through": str(combined.date.max().date()), "model": bundle["report"]["selected_model"], "schedule_scope": "league_only"}


def predict_with_goal_api(home_id, away_id, home_name, away_name, match_date):
    return _cached_prediction(home_id,away_id,home_name,away_name,match_date,MODEL_PATH.stat().st_mtime_ns,int(time.time()//600))


def find_fixture_ids(api_key, home_name, away_name, match_date):  # 일정에서 양 팀 ID 자동 조회
    url = f"https://api.goal-api.com/v1/leagues/{EPL_ID}/fixtures"  # EPL 경기 일정 주소
    home_name, away_name = canonical_team(home_name), canonical_team(away_name)
    for match in iter_fixtures(api_key):
        if (str(match.get('matchDate',''))[:10] == str(match_date)[:10]
            and canonical_team(match.get('homeTeamName','')) == home_name
            and canonical_team(match.get('awayTeamName','')) == away_name):
            if match.get('matchStatus') != 'NOT_STARTED' and match.get('matchStatus') not in ['SCHEDULED', 'NS']:
                if match.get('matchStatus') == 'FINISHED' or match.get('matchLive'):
                    raise ValueError('이미 시작했거나 종료된 경기입니다.')
            return match['homeTeamId'], match['awayTeamId']
    raise ValueError("해당 일정이 조회되지 않았습니다. 날짜/팀명을 확인하거나 일정 조회 범위를 늘려주세요")


def main():                                                 # 전체 프로그램 실행
    home_name = "Arsenal"                                    # 예측 홈팀
    away_name = "Man City"                                  # 예측 원정팀
    match_date = "2026-11-29"                                # 예측 경기 날짜

    # Environment loaded once by package configuration.
    load_dotenv(ROOT / ".env", override=False)                # API 키 불러오기
    api_key = os.getenv("GOAL_API_KEY", "").strip()           # 키 가져오기
    if not api_key:                                           # 키가 없으면
        raise ValueError(".env에 GOAL_API_KEY가 없습니다")       # 안내 오류
    home_id, away_id = find_fixture_ids(                      # 일정에서 실제 팀 ID 검색
        api_key, home_name, away_name, match_date             # 홈팀·원정팀·날짜
    )
    predict_with_goal_api(home_id, away_id, home_name, away_name, match_date)  # 예측 실행


if __name__ == "__main__":                                   # 파일을 직접 실행하면
    main()                                                    # 전체 과정 시작
