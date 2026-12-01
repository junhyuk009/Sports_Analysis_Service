"""
EPL AI 검색 메인 서비스
- epl_players.csv (402명 선수 기준명) 및 Goal API 실시간 축구 데이터 연동
- 토큰 정밀 스코어링 + difflib 유사도 매칭을 통한 외래어/오타 자동 해결
- OpenAI GPT-4.1-mini 기반 RAG 파이프라인 (2026-2027 시즌 실시간 + 과거 역사 분리)
"""

from datetime import datetime, timedelta
import difflib
from functools import lru_cache
import json
import os
import re
import unicodedata
from typing import Any, Dict, List, Optional
from dotenv import load_dotenv
from openai import OpenAI
import pandas as pd
import requests


# .env 로드 (프로젝트 루트 탐색)
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
load_dotenv(os.path.join(ROOT_DIR, ".env"))
load_dotenv(os.path.join(ROOT_DIR, "..", ".env"))
load_dotenv()


# API 키 및 기본 설정
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
client = OpenAI(api_key=OPENAI_API_KEY, timeout=40.0)

GOAL_API_KEY = os.getenv("GOAL_API_KEY")
GOAL_BASE_URL = os.getenv("GOAL_API_URL", "https://api.goal-api.com/v1")
GOAL_HEADERS = {"Authorization": f"Bearer {GOAL_API_KEY}"}
REQUEST_TIMEOUT = 10


# CSV 데이터 로드 (src/backend/database/epl_players.csv)
CSV_PATH = os.path.join(ROOT_DIR, "src", "backend", "database", "epl_players.csv")
if not os.path.exists(CSV_PATH):
    CSV_PATH = os.path.join(os.path.dirname(__file__), "..", "database", "epl_players.csv")
players_df = pd.read_csv(CSV_PATH) if os.path.exists(CSV_PATH) else pd.DataFrame()


# 문자열 정규화 헬퍼 (라틴 악센트/특수문자 제거, 한글 음절 보존)
def _normalize_text(text: str) -> str:
    if not text:
        return ""
    # Ø, ø, ß 등 NFKD로 분해되지 않는 라틴 특수문자 치환
    replacements = {
        "ø": "o", "Ø": "o",
        "æ": "ae", "Æ": "ae",
        "ß": "ss",
        "đ": "d", "Đ": "d",
        "ł": "l", "Ł": "l",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    # 한글 음절(가-힣)은 자모 분해하지 않고, 라틴 악센트만 제거
    out_chars = []
    for ch in text:
        if "\uac00" <= ch <= "\ud7a3":
            out_chars.append(ch)
        else:
            decomposed = unicodedata.normalize("NFKD", ch)
            out_chars.extend(c for c in decomposed if not unicodedata.combining(c))
    stripped = "".join(out_chars)
    # 한글/영문/숫자/공백 외 특수문자(?, (, ) 등)는 공백으로 치환
    cleaned = re.sub(r"[^0-9a-zA-Z가-힣\s]", " ", stripped.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


# 402명 선수 기준명 정밀 매칭 헬퍼
def find_player_in_csv(query: str):
    if not query or players_df.empty:
        return None

    q_norm = _normalize_text(query)
    if not q_norm or len(q_norm) < 2:
        return None

    q_nospace = q_norm.replace(" ", "")
    q_tokens = q_norm.split()

    best_row = None
    best_score = 0.0

    for _, row in players_df.iterrows():
        ko_norm = _normalize_text(str(row["player_ko"]))
        en_norm = _normalize_text(str(row["player_en"]))
        ko_nospace = ko_norm.replace(" ", "")
        en_nospace = en_norm.replace(" ", "")

        # 전체 이름 정확 일치
        if q_nospace == ko_nospace or q_nospace == en_nospace:
            return row

        ko_tokens = ko_norm.split()
        en_tokens = en_norm.split()
        all_tokens = ko_tokens + en_tokens

        # 다중 단어 쿼리
        if len(q_tokens) >= 2:
            # 공백 제거 후 부분 포함 검사
            if len(q_nospace) >= 3 and (q_nospace in ko_nospace or q_nospace in en_nospace):
                score = 0.96
                if score > best_score:
                    best_score = score
                    best_row = row
                continue

            # 각 쿼리 토큰이 한글 또는 영문 이름 토큰과 모두 유사해야 매칭
            for cand_tokens in (ko_tokens, en_tokens):
                if not cand_tokens:
                    continue
                token_scores = []
                for qt in q_tokens:
                    if len(qt) == 1:
                        best_t = 1.0 if any(ct == qt for ct in cand_tokens) else 0.0
                    else:
                        best_t = max(
                            difflib.SequenceMatcher(None, qt, ct).ratio()
                            for ct in cand_tokens
                        )
                    token_scores.append(best_t)

                # 모든 토큰이 최소 0.60 이상 일치하고, 평균 유사도가 0.72 이상일 때만 후보로 인정
                if min(token_scores) >= 0.60:
                    avg_score = sum(token_scores) / len(token_scores)
                    if avg_score >= 0.72 and avg_score > best_score:
                        best_score = avg_score
                        best_row = row
        else:
            # 단일 단어 쿼리, 단어 단위 정확 일치 우선
            if q_norm in all_tokens:
                score = 0.95
                if score > best_score:
                    best_score = score
                    best_row = row
                continue

            # 한글/영문 토큰 및 전체 이름과 유사도 비교
            is_korean = bool(re.search(r"[가-힣]", q_norm))
            # 한글 외래어 표기 차 허용
            threshold = 0.65 if (is_korean and len(q_norm) >= 3) else 0.78

            cand_pool = [t for t in all_tokens if len(t) >= 2]
            if len(q_nospace) >= 4:
                cand_pool.extend([ko_nospace, en_nospace])

            if cand_pool:
                sim = max(
                    difflib.SequenceMatcher(None, q_nospace, ct).ratio()
                    for ct in cand_pool
                )
                if sim >= threshold and sim > best_score:
                    best_score = sim
                    best_row = row

    return best_row


# 프리미어리그 고유 ID 캐싱
@lru_cache(maxsize=1)
def get_premier_league_id() -> Optional[str]:
    try:
        res = requests.get(
            f"{GOAL_BASE_URL}/leagues",
            headers=GOAL_HEADERS,
            params={"search": "Premier League"},
            timeout=REQUEST_TIMEOUT,
        )
        if res.status_code == 200:
            for lg in res.json().get("data", []):
                if lg.get("countryName") == "England" or lg.get("name") == "Premier League":
                    return lg.get("id")
    except requests.RequestException:
        pass
    return None


# 프리미어리그 20개 구단 카탈로그 캐싱 (teamId + Goal API 공식명 1회만 조회)
@lru_cache(maxsize=1)
def get_pl_team_catalog() -> tuple:
    pl_id = get_premier_league_id()
    if not pl_id:
        return ()
    try:
        res = requests.get(
            f"{GOAL_BASE_URL}/standings/{pl_id}",
            headers=GOAL_HEADERS,
            timeout=REQUEST_TIMEOUT,
        )
        if res.status_code == 200:
            return tuple(
                (row.get("teamId"), row.get("teamName", ""))
                for row in res.json().get("data", [])
                if row.get("teamId") and row.get("teamName")
            )
    except requests.RequestException:
        pass
    return ()


# 프리미어리그 20개 구단의 teamId 목록 조회
def get_pl_team_ids() -> set:
    return {tid for tid, _ in get_pl_team_catalog()}


# 프리미어리그 20개 구단 공식 명칭 정규화 (CSV + Goal API 양쪽 지원)
def normalize_pl_team_name(name: str) -> str:
    if not name:
        return ""

    ACRONYMS = {
        "맨유": "Manchester Utd",
        "맨시티": "Manchester City",
        "스퍼스": "Tottenham Hotspur",
        "아스널": "Arsenal",
        "아스날": "Arsenal",
        "브라이튼": "Brighton & Hove Albion",
        "브라이턴": "Brighton & Hove Albion",
        "에버튼": "Everton",
        "에버턴": "Everton",
        "크리스탈 팰리스": "Crystal Palace",
        "크리스털 팰리스": "Crystal Palace",
    }
    stripped = name.strip()
    if stripped in ACRONYMS:
        return ACRONYMS[stripped]

    clean = _normalize_text(stripped).replace(" ", "")
    if not clean:
        return stripped

    # 1. CSV 구단 목록에서 정확/포함 매칭
    if not players_df.empty:
        csv_teams = players_df[["team", "team_ko"]].drop_duplicates()
        for _, row in csv_teams.iterrows():
            t_en = str(row["team"])
            t_ko = str(row["team_ko"])
            t_en_clean = _normalize_text(t_en).replace(" ", "")
            t_ko_clean = _normalize_text(t_ko).replace(" ", "")

            if clean == t_en_clean or clean == t_ko_clean:
                if "manchester" in t_en_clean and ("utd" in t_en_clean or "united" in t_en_clean):
                    return "Manchester Utd"
                return t_en

        for _, row in csv_teams.iterrows():
            t_en = str(row["team"])
            t_ko = str(row["team_ko"])
            t_en_clean = _normalize_text(t_en).replace(" ", "")
            t_ko_clean = _normalize_text(t_ko).replace(" ", "")

            if len(clean) >= 2 and (
                (t_en_clean and (clean in t_en_clean or t_en_clean in clean))
                or (t_ko_clean and (clean in t_ko_clean or t_ko_clean in clean))
            ):
                if "manchester" in t_en_clean and ("utd" in t_en_clean or "united" in t_en_clean):
                    return "Manchester Utd"
                return t_en

        # 2. 발음 오타(cutoff 0.65로 높여 비-EPL 구단 오매칭 방지)
        team_names = {}
        for _, row in csv_teams.iterrows():
            team_names[_normalize_text(str(row["team_ko"])).replace(" ", "")] = row["team"]
            team_names[_normalize_text(str(row["team"])).replace(" ", "")] = row["team"]

        matches = difflib.get_close_matches(clean, team_names.keys(), n=1, cutoff=0.65)
        if matches:
            res = team_names[matches[0]]
            if "manchester" in str(res).lower() and "united" in str(res).lower():
                return "Manchester Utd"
            return res

    return stripped


# 두 구단명이 같은 EPL 구단인지 양방향 판별 (Tottenham <-> Tottenham Hotspur 등 해결)
def is_same_team(name1: str, name2: str) -> bool:
    if not name1 or not name2:
        return False
    n1 = normalize_pl_team_name(name1)
    n2 = normalize_pl_team_name(name2)
    c1 = _normalize_text(n1).replace(" ", "")
    c2 = _normalize_text(n2).replace(" ", "")
    if not c1 or not c2:
        return False
    if c1 == c2:
        return True
    # Manchester City vs Manchester Utd 충돌 방지
    if "manchester" in c1 and "manchester" in c2:
        return ("city" in c1 and "city" in c2) or (
            ("utd" in c1 or "united" in c1) and ("utd" in c2 or "united" in c2)
        )
    return (len(c1) >= 4 and c1 in c2) or (len(c2) >= 4 and c2 in c1)


# 입력 팀명을 실제 Goal API EPL 구단(team_id, api_name)으로 해석 (비-EPL이면 None)
def resolve_pl_team(name: str) -> Optional[Dict[str, str]]:
    if not name:
        return None
    norm = normalize_pl_team_name(name)
    for tid, api_name in get_pl_team_catalog():
        if is_same_team(norm, api_name):
            return {"team_id": tid, "api_name": api_name, "norm_name": norm}
    return None


# UTC ISO 문자열 -> KST datetime 변환 헬퍼
def _utc_to_kst(kickoff_utc: str) -> Optional[datetime]:
    if not kickoff_utc:
        return None
    try:
        utc_dt = datetime.fromisoformat(kickoff_utc.replace("Z", "+00:00"))
        return utc_dt + timedelta(hours=9)
    except ValueError:
        return None


# 선수 프로필 조회 (나이, 키, 생년, 등번호, 포지션, 소속 클럽)
def get_player_profile(name: str) -> Dict[str, Any]:
    if not name or players_df.empty:
        return {}

    r = find_player_in_csv(name)
    if r is not None:
        return {
            "player": f"{r['player_ko']} ({r['player_en']})",
            "player_ko": str(r["player_ko"]),
            "player_en": str(r["player_en"]),
            "club": f"{r['team_ko']} ({r['team']})",
            "age": int(r["age"]) if pd.notna(r["age"]) else None,
            "birth_year": int(r["birth_year"]) if pd.notna(r["birth_year"]) else None,
            "height_cm": int(r["height_cm"]) if pd.notna(r["height_cm"]) else None,
            "number": int(r["number"]) if pd.notna(r["number"]) else None,
            "position": str(r["position"]),
            "country": str(r["country"]),
        }
    return {}


# 리그(또는 특정 구단) 선수 신체 스펙 랭킹 조회
def get_player_spec_ranking(category: str, top_n: int = 3, team_name: str = "") -> Dict[str, Any]:
    if players_df.empty:
        return {}

    df = players_df
    scope_label = "프리미어리그 전체"
    if team_name:
        team_mask = df["team"].apply(lambda t: is_same_team(str(t), team_name)) | df["team_ko"].apply(
            lambda t: is_same_team(str(t), team_name)
        )
        df = df[team_mask]
        if df.empty:
            return {
                "error": "NON_EPL_TEAM",
                "team": team_name,
                "message": f"{team_name}은(는) 현재 2026-2027 프리미어리그 소속 구단이 아니거나 선수 데이터가 없습니다.",
            }
        scope_label = f"{df.iloc[0]['team_ko']} ({df.iloc[0]['team']})"

    rankings = {
        "youngest": (df.sort_values(by="age").head(top_n), f"{scope_label} 최연소 선수 (나이가 가장 어린 선수)"),
        "oldest": (df.sort_values(by="age", ascending=False).head(top_n), f"{scope_label} 최연장 선수 (나이가 가장 많은 선수)"),
        "tallest": (df.sort_values(by="height_cm", ascending=False).head(top_n), f"{scope_label} 최장신 선수 (키가 가장 큰 선수)"),
        "shortest": (df.sort_values(by="height_cm").head(top_n), f"{scope_label} 최단신 선수 (키가 가장 작은 선수)"),
    }

    if category not in rankings:
        return {}

    sub, desc = rankings[category]
    return {
        "scope": scope_label,
        "category": category,
        "description": desc,
        "ranking": [
            {
                "rank": idx + 1,
                "player": f"{r['player_ko']} ({r['player_en']})",
                "team": f"{r['team_ko']} ({r['team']})",
                "age": f"{int(r['age'])}세 ({int(r['birth_year'])}년생)",
                "height": f"{int(r['height_cm'])}cm",
                "position": r["position"],
                "number": f"{int(r['number'])}번",
            }
            for idx, r in enumerate(sub.to_dict(orient="records"))
        ],
    }


# 프리미어리그 경기 일정 조회 (UTC/KST 시차, 팀명 양방향 매칭, 두 팀 맞대결 일정 지원)
def fetch_pl_schedule(
    team_name: str = "",
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    team2: str = "",
) -> Dict[str, Any]:
    pl_id = get_premier_league_id()
    if not pl_id:
        return {}

    today_kst = datetime.now().strftime("%Y-%m-%d")
    search_from = date_from if date_from else today_kst
    # 두 팀 맞대결 일정 조회 시 날짜 지정이 없으면 시즌 끝까지 탐색
    if date_to:
        search_to = date_to
    elif team_name and team2:
        search_to = "2027-06-30"
    else:
        search_to = (datetime.now() + timedelta(days=45)).strftime("%Y-%m-%d")

    try:
        api_from = (datetime.strptime(search_from, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
        api_to = (datetime.strptime(search_to, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
    except ValueError:
        api_from = today_kst
        api_to = (datetime.now() + timedelta(days=45)).strftime("%Y-%m-%d")

    all_season_matches = []

    # 1. 특정 팀 일정을 물어본 경우
    if team_name:
        t1_info = resolve_pl_team(team_name)
        if not t1_info:
            return {
                "error": "NON_EPL_TEAM",
                "team": team_name,
                "message": f"{team_name}은(는) 2026-2027 프리미어리그(EPL) 소속 구단이 아닙니다.",
            }

        t2_info = None
        if team2:
            t2_info = resolve_pl_team(team2)
            if not t2_info:
                return {
                    "error": "NON_EPL_TEAM",
                    "team": team2,
                    "message": f"{team2}은(는) 2026-2027 프리미어리그(EPL) 소속 구단이 아닙니다.",
                }

        team_id = t1_info["team_id"]
        official_team_name = t1_info["api_name"]
        t2_api_name = t2_info["api_name"] if t2_info else ""

        # 과거 경기(사용자가 과거 날짜를 조회하거나 맞대결 이력 필요 시)
        if search_from < today_kst:
            try:
                r_res = requests.get(
                    f"{GOAL_BASE_URL}/teams/{team_id}/results",
                    headers=GOAL_HEADERS,
                    timeout=REQUEST_TIMEOUT,
                )
            except requests.RequestException:
                r_res = None

            if r_res and r_res.status_code == 200:
                past_matches = r_res.json().get("data", [])
                for m in past_matches:
                    if m.get("leagueId") != pl_id:
                        continue
                    kst_dt = _utc_to_kst(m.get("kickoffUtc", ""))
                    m_date_str = kst_dt.strftime("%Y-%m-%d") if kst_dt else str(m.get("matchDate", ""))[:10]
                    if not (search_from <= m_date_str <= search_to):
                        continue

                    home = m.get("homeTeamName", "")
                    away = m.get("awayTeamName", "")
                    if t2_api_name and not (is_same_team(home, t2_api_name) or is_same_team(away, t2_api_name)):
                        continue

                    is_home = is_same_team(official_team_name, home)
                    all_season_matches.append({
                        "status": "종료",
                        "date": kst_dt.strftime("%Y-%m-%d %H:%M KST") if kst_dt else m.get("matchDate"),
                        "match": f"{home} {m.get('homeTeamScore')} : {m.get('awayTeamScore')} {away}",
                        "home_team": home,
                        "away_team": away,
                        "venue": f"{official_team_name} 기준 {'홈' if is_home else '원정'}",
                        "tournament": "Premier League",
                    })

        # 미래 예정 경기 (KST 시차 변환)
        try:
            f_res = requests.get(
                f"{GOAL_BASE_URL}/teams/{team_id}/fixtures",
                headers=GOAL_HEADERS,
                timeout=REQUEST_TIMEOUT,
            )
        except requests.RequestException:
            f_res = None

        if f_res and f_res.status_code == 200:
            future_fixtures = f_res.json().get("data", [])
            for f in future_fixtures:
                if f.get("leagueId") != pl_id:
                    continue
                kst_dt = _utc_to_kst(f.get("kickoffUtc", ""))
                if not kst_dt:
                    continue
                kst_date_str = kst_dt.strftime("%Y-%m-%d")
                if not (search_from <= kst_date_str <= search_to):
                    continue

                home = f.get("homeTeamName", "")
                away = f.get("awayTeamName", "")
                if t2_api_name and not (is_same_team(home, t2_api_name) or is_same_team(away, t2_api_name)):
                    continue

                is_home = is_same_team(official_team_name, home)
                all_season_matches.append({
                    "status": "예정",
                    "date": kst_dt.strftime("%Y-%m-%d %H:%M KST"),
                    "match": f"{home} vs {away}",
                    "home_team": home,
                    "away_team": away,
                    "venue": f"{official_team_name} 기준 {'홈' if is_home else '원정'}",
                    "tournament": "Premier League",
                })

        all_season_matches.sort(key=lambda x: x.get("date", ""))

        result_payload: Dict[str, Any] = {
            "team": official_team_name,
            "opponent": t2_api_name if t2_api_name else None,
            "league": "Premier League",
            "period": f"{search_from} ~ {search_to}",
            "total_matches_found": len(all_season_matches),
            "season_matches": all_season_matches,
        }

        # 두 팀이 모두 지정됐을 때 각 팀의 가장 가까운 다음 경기도 함께 참고용으로 첨부
        if t2_info:
            result_payload["note"] = (
                f"두 팀({official_team_name} vs {t2_api_name})의 맞대결 예정 일정입니다."
                if all_season_matches
                else f"조회 기간({search_from} ~ {search_to}) 내 {official_team_name}와 {t2_api_name}의 예정된 맞대결이 없습니다."
            )
        return result_payload

    # 2. 특정 팀 언급 없는 리그 전체 일정인 경우
    params = {
        "leagueId": pl_id,
        "from": api_from,
        "to": api_to,
        "status": "SCHEDULED",
    }
    try:
        res = requests.get(
            f"{GOAL_BASE_URL}/fixtures",
            headers=GOAL_HEADERS,
            params=params,
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException:
        return {}

    if res.status_code == 200:
        fixtures = res.json().get("data", [])
        for f in fixtures:
            kst_dt = _utc_to_kst(f.get("kickoffUtc", ""))
            if not kst_dt:
                continue
            kst_date_str = kst_dt.strftime("%Y-%m-%d")

            if search_from <= kst_date_str <= search_to:
                all_season_matches.append({
                    "status": "예정",
                    "date": kst_dt.strftime("%Y-%m-%d %H:%M KST"),
                    "match": f"{f.get('homeTeamName')} vs {f.get('awayTeamName')}",
                    "home_team": f.get("homeTeamName"),
                    "away_team": f.get("awayTeamName"),
                    "tournament": "Premier League",
                })

        all_season_matches.sort(key=lambda x: x.get("date", ""))

    return {
        "league": "Premier League",
        "period": f"{search_from} ~ {search_to}",
        "total_fixtures": len(all_season_matches),
        "fixtures": all_season_matches,
    }


# 프리미어리그 현재 순위표 조회
def fetch_pl_standings() -> Dict[str, Any]:
    pl_id = get_premier_league_id()
    if not pl_id:
        return {}

    try:
        res = requests.get(
            f"{GOAL_BASE_URL}/standings/{pl_id}",
            headers=GOAL_HEADERS,
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException:
        return {}

    if res.status_code != 200:
        return {}

    standings = res.json().get("data", [])
    top_teams = []
    for row in standings:
        top_teams.append({
            "rank": str(row.get("overallLeaguePosition")),
            "team": row.get("teamName"),
            "points": str(row.get("overallLeaguePTS")),
            "played": str(row.get("overallLeaguePlayed")),
            "record": f"{row.get('overallLeagueW')}승 {row.get('overallLeagueD')}무 {row.get('overallLeagueL')}패",
            "goals_for": str(row.get("overallLeagueGF")),
            "goals_against": str(row.get("overallLeagueGA")),
        })
    return {
        "league": "Premier League",
        "season": "2026-2027",
        "standings": top_teams,
    }


# 지난 경기 결과 조회 (KST 날짜 필터링 + 양방향 팀명 매칭 + 맞대결 필터 지원)
def fetch_pl_results(
    team_name: str = "",
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    team2: str = "",
) -> Dict[str, Any]:
    pl_id = get_premier_league_id()
    if not pl_id:
        return {}

    t1_info = None
    if team_name:
        t1_info = resolve_pl_team(team_name)
        if not t1_info:
            return {
                "error": "NON_EPL_TEAM",
                "team": team_name,
                "message": f"{team_name}은(는) 2026-2027 프리미어리그(EPL) 소속 구단이 아닙니다.",
            }

    t2_info = None
    if team2:
        t2_info = resolve_pl_team(team2)
        if not t2_info:
            return {
                "error": "NON_EPL_TEAM",
                "team": team2,
                "message": f"{team2}은(는) 2026-2027 프리미어리그(EPL) 소속 구단이 아닙니다.",
            }

    official_team = t1_info["api_name"] if t1_info else ""
    official_team2 = t2_info["api_name"] if t2_info else ""

    try:
        res = requests.get(
            f"{GOAL_BASE_URL}/results/league/{pl_id}",
            headers=GOAL_HEADERS,
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException:
        return {}

    if res.status_code != 200:
        return {}

    matches = res.json().get("data", [])
    matches.sort(key=lambda x: x.get("kickoffUtc", ""), reverse=True)

    team_filtered_results = []
    date_filtered_results = []

    for m in matches:
        home = m.get("homeTeamName", "")
        away = m.get("awayTeamName", "")

        if official_team and not (is_same_team(official_team, home) or is_same_team(official_team, away)):
            continue
        if official_team2 and not (is_same_team(official_team2, home) or is_same_team(official_team2, away)):
            continue

        kst_dt = _utc_to_kst(m.get("kickoffUtc", ""))
        kst_date_str = kst_dt.strftime("%Y-%m-%d") if kst_dt else str(m.get("matchDate", ""))[:10]
        display_date = kst_dt.strftime("%Y-%m-%d %H:%M KST") if kst_dt else m.get("matchDate")

        entry = {
            "date_kst": display_date,
            "date_utc": m.get("matchDate"),
            "match": f"{home} {m.get('homeTeamScore')} : {m.get('awayTeamScore')} {away}",
            "home": home,
            "away": away,
            "home_score": m.get("homeTeamScore"),
            "away_score": m.get("awayTeamScore"),
            "status": "종료",
        }
        team_filtered_results.append(entry)

        if date_from or date_to:
            d_from = date_from or "2026-01-01"
            d_to = date_to or "2027-12-31"
            if d_from <= kst_date_str <= d_to:
                date_filtered_results.append(entry)

    # 날짜 조건이 명시된 경우 해당 날짜 경기만 정확히 반환 (없으면 최근 경기 참고용 분리 제공)
    if date_from or date_to:
        period_str = f"{date_from or ''} ~ {date_to or ''}".strip(" ~")
        return {
            "team": official_team if official_team else "전체",
            "opponent": official_team2 if official_team2 else None,
            "requested_period_kst": period_str,
            "matches_in_requested_period": date_filtered_results,
            "note": (
                f"요청하신 한국시간(KST) 기준 {period_str} 기간의 경기 결과입니다."
                if date_filtered_results
                else f"요청하신 한국시간(KST) 기준 {period_str}에는 치러진 프리미어리그 경기가 없습니다. 아래 latest_results_reference는 가장 최근 경기 참고용입니다."
            ),
            "latest_results_reference": team_filtered_results[:5] if not date_filtered_results else [],
        }

    return {
        "team": official_team if official_team else "전체",
        "opponent": official_team2 if official_team2 else None,
        "recent_results": team_filtered_results[:10] if not official_team else team_filtered_results[:5],
    }


# 득점 순위 및 선수 골 기록 (양방향 팀명 매칭 + 팀 필터 빈 결과 정직 안내)
def fetch_pl_scorers(player_name: str = "", team_name: str = "") -> Dict[str, Any]:
    pl_id = get_premier_league_id()
    if not pl_id:
        return {}

    t_info = None
    if team_name:
        t_info = resolve_pl_team(team_name)
        if not t_info:
            return {
                "error": "NON_EPL_TEAM",
                "team": team_name,
                "message": f"{team_name}은(는) 2026-2027 프리미어리그(EPL) 소속 구단이 아닙니다.",
            }
    official_team = t_info["api_name"] if t_info else ""

    try:
        res = requests.get(
            f"{GOAL_BASE_URL}/leagues/{pl_id}/top-scorers",
            headers=GOAL_HEADERS,
            params={"limit": 100},
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException:
        return {}

    if res.status_code != 200:
        return {}

    scorers = res.json().get("data", [])
    # Goal API가 goals를 문자열('10' < '2')로 정렬하는 버그 방어 -> 숫자 기준으로 재정렬
    scorers.sort(
        key=lambda s: (
            -int(s.get("goals") or 0),
            int(s.get("playerPlace") or 999),
        )
    )
    results = []

    def _build_scorer_entry(s: Dict[str, Any]) -> Dict[str, Any]:
        p_name = s.get("playerName", "")
        t_name = s.get("teamName", "")
        g = int(s.get("goals") or 0)
        a = int(s.get("assists") or 0)

        m_row = find_player_in_csv(p_name)
        display_player = f"{m_row['player_ko']} ({m_row['player_en']})" if m_row is not None else p_name
        display_team = f"{m_row['team_ko']} ({m_row['team']})" if m_row is not None else t_name

        return {
            "rank": s.get("playerPlace"),
            "player": display_player,
            "team": display_team,
            "goals": g,
            "assists": a,
            "attack_points": g + a,
        }

    # 선수 검색 키워드에 한글, 영문 모두 포함
    csv_row = find_player_in_csv(player_name) if player_name else None
    search_keywords = []
    if csv_row is not None:
        search_keywords = [_normalize_text(str(csv_row["player_en"])), _normalize_text(str(csv_row["player_ko"]))]
    elif player_name:
        search_keywords = [_normalize_text(player_name)]

    if search_keywords or official_team:
        for s in scorers:
            p_name = s.get("playerName", "")
            t_name = s.get("teamName", "")
            p_norm = _normalize_text(p_name)

            matched = False
            if search_keywords:
                matched = any(kw and (kw in p_norm or p_norm in kw) for kw in search_keywords)
            elif official_team and is_same_team(official_team, t_name):
                matched = True

            if matched:
                results.append(_build_scorer_entry(s))

    # 특정 팀/선수를 찾았는데 리그 상위 득점자 표에 없는 경우, 엉뚱한 타팀 선수로 채우지 않고 명시적으로 안내
    if not results:
        if official_team:
            return {
                "league": "Premier League",
                "team": official_team,
                "top_scorers": [],
                "note": f"현재 Goal API의 리그 상위 득점자(top-scorers) 순위표에는 {official_team} 소속 선수가 등재되어 있지 않습니다.",
            }
        if player_name:
            return {
                "league": "Premier League",
                "player": player_name,
                "top_scorers": [],
                "note": f"현재 프리미어리그 득점 순위표에서 '{player_name}' 선수의 기록을 찾을 수 없습니다.",
            }
        results = [_build_scorer_entry(s) for s in scorers[:20]]

    return {
        "league": "Premier League",
        "team": official_team if official_team else "전체",
        "top_scorers": results,
    }


# 선수 개인 상세 통계 조회 (출전 수, 골, 도움, 평점, 슈팅 등)
def fetch_player_personal_stats(player_name: str) -> Dict[str, Any]:
    if not player_name:
        return {}

    csv_row = find_player_in_csv(player_name)
    club_prof = get_player_profile(player_name)

    if csv_row is not None:
        api_query = str(csv_row["player_en"])
        display_name = f"{csv_row['player_ko']} ({csv_row['player_en']})"
        canonical_club = f"{csv_row['team_ko']} ({csv_row['team']})"
    else:
        api_query = player_name.strip()
        display_name = player_name.strip()
        canonical_club = ""

    # Goal API 검색 (영문 쿼리)
    try:
        res = requests.get(
            f"{GOAL_BASE_URL}/players",
            headers=GOAL_HEADERS,
            params={"search": api_query},
            timeout=REQUEST_TIMEOUT,
        )
        if res.status_code != 200:
            return club_prof if club_prof else {
                "player": display_name,
                "is_premier_league": False,
                "note": f"'{display_name}' 선수는 현재 2026-2027 프리미어리그(EPL) 선수 명단에 없거나 API에서 기록을 찾을 수 없습니다.",
            }
        players = res.json().get("data", [])
    except requests.RequestException:
        return club_prof if club_prof else {}

    pl_ids = get_pl_team_ids()
    q_norm = _normalize_text(api_query)

    # 1순위: EPL 소속이면서 이름이 정확/유사하게 일치하는 선수
    target = None
    for p in players:
        p_norm = _normalize_text(p.get("name", ""))
        if p.get("teamId") in pl_ids and (q_norm in p_norm or p_norm in q_norm):
            target = p
            break
    # 2순위: 이름 일치 선수
    if not target:
        for p in players:
            p_norm = _normalize_text(p.get("name", ""))
            if q_norm in p_norm or p_norm in q_norm:
                target = p
                break
    if not target and players:
        target = players[0]

    if not target:
        if club_prof:
            return club_prof
        return {
            "player": display_name,
            "is_premier_league": False,
            "note": f"'{display_name}' 선수는 현재 2026-2027 프리미어리그(EPL) 소속이 아니거나 기록 데이터를 찾을 수 없습니다.",
        }

    pid = target.get("id")
    target_team_id = target.get("teamId")
    is_epl = target_team_id in pl_ids

    try:
        stat_res = requests.get(
            f"{GOAL_BASE_URL}/players/{pid}/statistics",
            headers=GOAL_HEADERS,
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException:
        stat_res = None

    def _build_note(api_team_name: str) -> str:
        if is_epl:
            return "2026-2027 프리미어리그 소속 구단 경기 기록입니다."
        actual_club = club_prof.get("club") if club_prof else canonical_club
        if actual_club:
            return f"선수의 실제 프리미어리그 소속 클럽은 {actual_club}이며, 현재 API 기록은 {api_team_name}(국가대표팀/타 대회) 기준 출전 기록입니다."
        return f"해당 선수는 현재 2026-2027 프리미어리그(EPL) 소속 선수가 아닙니다. (조회된 소속: {api_team_name})"

    if stat_res and stat_res.status_code == 200:
        s_data = stat_res.json().get("data", {})
        basic = s_data.get("basic", {})
        perf = s_data.get("performance", {})
        attack = s_data.get("attacking", {})
        goals = int(perf.get("goals") or 0)
        assists = int(perf.get("assists") or 0)
        api_team = (
            basic.get("team")
            or (target.get("team", {}).get("name") if isinstance(target.get("team"), dict) else target.get("team"))
            or canonical_club
            or "미확인"
        )

        return {
            "player": display_name,
            "team": api_team,
            "is_premier_league": is_epl,
            "note": _build_note(api_team),
            "club_profile": club_prof,
            "position": club_prof.get("position") if club_prof else basic.get("position"),
            "number": club_prof.get("number") if club_prof else basic.get("number"),
            "age": club_prof.get("age") if club_prof else basic.get("age"),
            "matches_played": perf.get("matchPlayed"),
            "goals": goals,
            "assists": assists,
            "attack_points": goals + assists,
            "rating": perf.get("rating"),
            "shots_total": attack.get("shotsTotal"),
            "key_passes": attack.get("keyPasses"),
            "yellow_cards": perf.get("yellowCards"),
            "red_cards": perf.get("redCards"),
        }

    api_team = (
        target.get("team", {}).get("name") if isinstance(target.get("team"), dict)
        else (target.get("team") or canonical_club or "미확인")
    )
    return {
        "player": display_name,
        "team": api_team,
        "is_premier_league": is_epl,
        "note": _build_note(api_team),
        "club_profile": club_prof,
        "goals": int(target.get("goals") or 0),
        "assists": int(target.get("assists") or 0),
        "attack_points": int(target.get("goals") or 0) + int(target.get("assists") or 0),
        "age": club_prof.get("age") if club_prof else target.get("age"),
        "rating": target.get("rating"),
    }


# 승부 예측 및 전력 분석을 위한 데이터 패키지 수집
def fetch_pl_prediction_data(
    team1: str,
    team2: str = "",
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> Dict[str, Any]:
    t1_info = resolve_pl_team(team1)
    if not t1_info:
        return {
            "error": "NON_EPL_TEAM",
            "team": team1,
            "message": f"{team1}은(는) 2026-2027 프리미어리그(EPL) 소속 구단이 아닙니다.",
        }
    t1_api = t1_info["api_name"]

    t2_api = ""
    if team2 and not is_same_team(team1, team2):
        t2_info = resolve_pl_team(team2)
        if not t2_info:
            return {
                "error": "NON_EPL_TEAM",
                "team": team2,
                "message": f"{team2}은(는) 2026-2027 프리미어리그(EPL) 소속 구단이 아닙니다.",
            }
        t2_api = t2_info["api_name"]

    # 1. 해당 매치 경기 정보 조회
    target_match = None
    if t2_api:
        # 두 팀 모두 지정된 경우: 시즌 전체 일정에서 정확한 맞대결 경기만 탐색
        fixture_data = fetch_pl_schedule(team_name=t1_api, date_from=date_from, date_to=date_to, team2=t2_api)
        matches = fixture_data.get("season_matches", [])
        if matches:
            target_match = matches[0]
    else:
        # 한 팀만 지정된 경우("아스날 다음 경기 이길까?"): 다음 예정 경기에서 상대팀 자동 추출!
        fixture_data = fetch_pl_schedule(team_name=t1_api, date_from=date_from, date_to=date_to)
        matches = fixture_data.get("season_matches", [])
        if matches:
            target_match = matches[0]
            home = target_match.get("home_team", "")
            away = target_match.get("away_team", "")
            t2_api = away if is_same_team(t1_api, home) else home

    # 2. 순위표에서 양 팀 전력 데이터 추출
    standings_data = fetch_pl_standings()
    t1_stat, t2_stat = None, None
    for st in standings_data.get("standings", []):
        tname = st.get("team", "")
        if is_same_team(t1_api, tname):
            t1_stat = st
        if t2_api and is_same_team(t2_api, tname):
            t2_stat = st

    # 3. 양 팀의 최근 경기 결과 (폼/흐름)
    t1_results = fetch_pl_results(team_name=t1_api).get("recent_results", [])
    t2_results = fetch_pl_results(team_name=t2_api).get("recent_results", []) if t2_api else []

    # 4. 두 팀이 이번 시즌 이미 치른 맞대결 결과도 있으면 참고용으로 첨부
    h2h_past = fetch_pl_results(team_name=t1_api, team2=t2_api).get("recent_results", []) if t2_api else []

    return {
        "analysis_type": "PRE_MATCH_PREDICTION",
        "match_info": target_match if target_match else "현재 시즌 남은 예정 맞대결 일정 없음 (양 팀 전력 및 최근 흐름 기준 분석)",
        "season_h2h_results": h2h_past,
        "team1": {"name": t1_api, "standings": t1_stat, "recent_results": t1_results[:3]},
        "team2": {"name": t2_api, "standings": t2_stat, "recent_results": t2_results[:3]} if t2_api else None,
    }


# OpenAI 이용한 의도, 팀명 및 날짜 범위 추출
def extract_intent(user_query: str) -> Dict[str, Any]:
    today_dt = datetime.now()
    today_str = today_dt.strftime("%Y-%m-%d")
    yesterday_str = (today_dt - timedelta(days=1)).strftime("%Y-%m-%d")

    prompt = f"""
    사용자의 축구 질문을 분석하세요.
    [기준 오늘 날짜]: {today_str} (어제: {yesterday_str}, 현재 축구 시즌: 2026-2027 시즌)

    1. 팀명/선수명: 한글은 공식 영문명으로 변환
       - 예: 아스날 -> Arsenal, 맨시티 -> Manchester City, 맨유 -> Manchester Utd, 토트넘 -> Tottenham, 브렌트퍼드/브랜트퍼드 -> Brentford
       - 만약 '맨유 대 브랜트퍼드'처럼 두 팀이 모두 언급되었다면 primary_team과 secondary_team에 각각 넣으세요.
       - 만약 두 명 이상의 선수를 비교하는 질문(예: '홀란드랑 살라 비교')이라면 player_name에 쉼표로 구분해 넣으세요 (예: "Erling Haaland, Mohamed Salah").
    2. 날짜/기간 추출 (KST 한국 시간 기준):
       - 사용자가 특정 시기나 날짜를 언급한 경우 date_from과 date_to(YYYY-MM-DD 형식)를 계산해 추출하세요.
         * 예: '어제' -> date_from: "{yesterday_str}", date_to: "{yesterday_str}"
         * 예: '내년 3월' -> date_from: "2027-03-01", date_to: "2027-03-31"
       - 날짜 언급이 없으면 null로 두세요.
    3. 의도 분류 (intent):
       - HISTORICAL : 현재 시즌(2026-2027) 이전의 과거 시즌 기록(예: 2023-24 시즌, 작년 25-26 시즌, 2022년 등)이나 역대 최다 우승, 역대 기록, 과거 수상 이력 등 축구 역사 관련 질문 (단, 이번 2026-2027 시즌 내의 '어제/지난주/최근 경기 결과'는 RESULTS로 분류)
       - PLAYER_PROFILE : 선수의 나이, 키, 생년, 등번호, 포지션, 소속 클럽, 또는 리그/팀별 최연소/최연장/최장신/최단신 선수 등 프로필 및 신체 스펙 관련 질문
       - PREDICTION : 누가 이길지, 승부 예측, 전력 분석, 맞대결 전망, 예상 스코어, 이번 시즌 우승 예측
       - SCHEDULED : 다음 경기 일정, 킥오프 시각, 언제 경기하는지, 특정 기간 일정
       - STANDINGS : 현재 2026-2027 시즌 리그 순위표, 승점, 몇 위인지, 강등권, 가장 득점 많은 팀, 최다 실점 팀, 골득실 등 팀별 순위 및 득실점 기록
       - RESULTS : 현재 2026-2027 시즌의 지난 경기 결과, 어제 경기, 최근 스코어, 전적
       - TOP_SCORERS : 현재 2026-2027 시즌 선수 개인 득점 순위, 개인 골/도움 기록, 공격포인트
       - OUT_OF_SCOPE : 비축구 질문
    4. 스펙 카테고리 (spec_category):
       - PLAYER_PROFILE 의도 중 최연소(가장 어린) -> "youngest", 최연장(가장 나이 많은) -> "oldest", 최장신(키 가장 큰) -> "tallest", 최단신(키 가장 작은) -> "shortest"
       - 해당 없으면 null

    JSON 형식으로만 답하세요:
    {{"intent": "...", "primary_team": null, "secondary_team": null, "player_name": null, "spec_category": null, "date_from": null, "date_to": null}}
    """

    try:
        res = client.chat.completions.create(
            model="gpt-4.1-mini",
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": user_query},
            ],
            response_format={"type": "json_object"},
        )
        return json.loads(res.choices[0].message.content)
    except Exception:
        return {"intent": "OUT_OF_SCOPE"}


# 다중 선수 입력("Erling Haaland, Mohamed Salah") 파싱 헬퍼
def _split_player_names(player_name: str) -> List[str]:
    if not player_name:
        return []
    return [p.strip() for p in re.split(r"[,/&]| vs ", player_name) if p.strip()]


# GOAL API 결합 AI 검색 메인
def process_ai_search(user_query: str) -> Dict[str, Any]:
    # 빈 문자열/공백 입력 즉시 차단 (불필요한 API 호출 방지)
    if not user_query or not user_query.strip():
        return {
            "answer": "질문을 입력해 주세요! 프리미어리그(EPL) 경기 일정, 순위, 경기 결과, 득점 순위, 승부 예측, 선수 정보에 대해 답변해 드립니다.",
            "sources": [],
        }

    intent_data = extract_intent(user_query)
    intent = intent_data.get("intent") or "OUT_OF_SCOPE"
    team1 = (intent_data.get("primary_team") or intent_data.get("team_name") or "").strip()
    team2 = (intent_data.get("secondary_team") or "").strip()
    player_name = (intent_data.get("player_name") or "").strip()
    date_from = intent_data.get("date_from")
    date_to = intent_data.get("date_to")

    # 기본값 초기화 (UnboundLocalError 방지)
    real_data: Dict[str, Any] = {}
    sys_prompt = ""

    # 비축구 질문 차단
    if intent == "OUT_OF_SCOPE":
        return {
            "answer": (
                "저는 프리미어리그(EPL) 데이터 전용 AI입니다. 경기 일정, 순위,"
                " 경기 결과, 득점 순위, 승부 예측, 선수 정보에 대해 물어봐 주세요!"
            ),
            "sources": [],
        }

    # 0. 과거 시즌 및 역대 기록 질문 분리 처리 (Goal API는 2026-2027 현재 시즌만 제공)
    if intent == "HISTORICAL":
        hist_sys_prompt = (
            "너는 EPL 축구 역사 및 기록 전문 해설위원이야.\n"
            "[중요 지침]:\n"
            "- 현재 시점은 2026-2027 프리미어리그 시즌(2026년)이며, 실시간 데이터 API는 2026-2027 현재 시즌 데이터만 제공하고 있어.\n"
            "- 사용자가 2023-24 시즌 이전(예: 2022-23 시즌, 손흥민 득점왕 시즌, 역대 최다 우승팀 등)의 확실한 과거 역사 기록을 물으면 정확하고 친절하게 한국어로 답변해줘.\n"
            "- 만약 사용자가 네가 정확히 확신할 수 없는 최근 과거 시즌(예: 2025-26 시즌 상세 기록 등)을 물었을 때는 절대로 추측하거나 지어내지 말고, "
            "'현재 실시간 데이터는 2026-2027 시즌 기준으로 제공되고 있어 해당 과거 시즌의 정확한 기록은 확인이 어렵습니다.'라고 솔직하게 안내해줘."
        )
        hist_res = client.chat.completions.create(
            model="gpt-4.1-mini",
            messages=[
                {"role": "system", "content": hist_sys_prompt},
                {"role": "user", "content": user_query},
            ],
        )
        return {
            "answer": hist_res.choices[0].message.content,
            "sources": [{"type": "HISTORICAL_KNOWLEDGE", "note": "과거 시즌/역대 기록 응답"}],
        }

    # 1. 승부 예측 / 전력 분석 / 우승 예측
    if intent == "PREDICTION":
        if team1:
            real_data = fetch_pl_prediction_data(team1, team2, date_from, date_to)
            sys_prompt = (
                "너는 최고의 EPL 축구 전술 분석가이자 해설위원이야. "
                "제공된 [실제 경기 일정(홈/원정), 양 팀의 리그 순위표(순위/승점/골득실), 최근 경기 결과(폼)] 팩트 데이터를 '반드시 빠짐없이 모두 언급'하여 분석해줘. "
                "특히 '어느 팀이 몇 위이고 승점이 몇 점인지', '홈/원정 여부', '최근 어떤 팀을 상대로 어떤 스코어로 이기고 졌는지'를 상세하게 제시한 뒤, "
                "양 팀의 전력과 흐름을 객관적으로 비교해 승부 예측(예상 스코어 포함)을 설득력 있게 한국어로 분석해줘. "
                "만약 error가 NON_EPL_TEAM이면 프리미어리그 소속 구단이 아니어서 분석할 수 없음을 친절히 안내해줘."
            )
        else:
            real_data = fetch_pl_standings()
            sys_prompt = (
                "너는 최고의 EPL 축구 전술 분석가이자 해설위원이야. "
                "제공된 [실제 프리미어리그 현재 순위표 데이터(순위, 승점, 경기 수, 골득실 등)]를 바탕으로, "
                "현재 우승 경쟁 중인 상위권 팀들의 순위와 승점 차이, 최근 흐름 등을 객관적이고 흥미진진하게 비교 분석하여 "
                "이번 시즌 우승 가능성이 높은 팀(우승 후보)과 그 이유를 설득력 있게 한국어로 분석해줘."
            )

    # 2. 일반 경기 일정 조회 (두 팀 맞대결 일정 포함)
    elif intent == "SCHEDULED":
        real_data = fetch_pl_schedule(team_name=team1, date_from=date_from, date_to=date_to, team2=team2)
        sys_prompt = (
            "너는 EPL 전문 해설위원이야. 제공된 실제 [GOAL API 경기 데이터]만 참고해서 정확하고 자연스럽게 한국어로 답변해줘. "
            "만약 error가 NON_EPL_TEAM이면 프리미어리그 소속 구단이 아님을 친절히 안내하고, "
            "조회된 경기가 0건이면 해당 기간에 예정된 경기가 없다고 정확히 안내해줘."
        )

    # 3. 순위표
    elif intent == "STANDINGS":
        real_data = fetch_pl_standings()
        sys_prompt = (
            "너는 EPL 전문 해설위원이야. 제공된 실제 [GOAL API 순위표 데이터]에는 팀별 순위, 승점뿐만 아니라 "
            "총 득점(goals_for), 총 실점(goals_against) 기록이 포함되어 있어. "
            "순위나 팀 최다 득점/실점 팀, 강등권 등을 물어보면 데이터를 정확히 비교하여 한국어로 답변해줘. "
            "만약 사용자가 프리미어리그에 없는 타 리그 구단(예: 바르셀로나, 레알 마드리드 등)을 물으면 EPL 소속이 아님을 안내해줘."
        )

    # 4. 지난 경기 결과 (날짜 및 두 팀 맞대결 지원)
    elif intent == "RESULTS":
        real_data = fetch_pl_results(team_name=team1, date_from=date_from, date_to=date_to, team2=team2)
        sys_prompt = (
            "너는 EPL 전문 해설위원이야. 제공된 실제 [GOAL API 경기 결과 데이터]를 바탕으로 한국시간(KST) 날짜와 스코어를 정확하게 한국어로 안내해줘. "
            "만약 matches_in_requested_period가 비어 있다면, 요청한 날짜에는 치러진 경기가 없음을 먼저 명확히 밝히고 "
            "latest_results_reference를 '가장 최근 경기 참고 정보'로 구분해서 안내해줘. 날짜를 절대 왜곡하지 마."
        )

    # 5. 득점 순위 및 선수 개인 기록 (다중 선수 비교 지원)
    elif intent == "TOP_SCORERS":
        player_list = _split_player_names(player_name)
        if len(player_list) >= 2:
            real_data = {
                "comparison_players": [fetch_player_personal_stats(p) for p in player_list]
            }
            sys_prompt = (
                "너는 EPL 전문 해설위원이야. 제공된 여러 선수의 [선수 상세 스탯 데이터]를 바탕으로 "
                "각 선수의 프리미어리그 소속 여부, 소속 클럽, 출전 경기 수, 골, 도움, 공격포인트, 평점 등을 객관적으로 비교 분석해줘.\n"
                "[주의사항]: 만약 어떤 선수가 프리미어리그 소속이 아니거나(is_premier_league가 False) 기록이 없다면, "
                "그 사실을 명확히 밝히고 없는 기록을 지어내지 마."
            )
        elif player_name:
            p_stats = fetch_player_personal_stats(player_name)
            if p_stats:
                real_data = p_stats
                sys_prompt = (
                    "너는 EPL 전문 해설위원이야. 제공된 선수의 실제 [선수 상세 스탯 데이터]를 바탕으로 "
                    "소속 클럽, 출전 경기 수, 골, 도움, 공격포인트(골+도움 합계), 평점 등을 정확하게 한국어로 분석해서 알려줘.\n"
                    "[주의사항]: 만약 데이터의 is_premier_league가 False이거나 note에 국가대표팀/타 리그/비소속 안내가 명시되어 있는 경우, "
                    "그 내용을 답변 서두에 반드시 명확히 밝혀줘. 절대로 국가대표팀이나 타 리그 기록을 프리미어리그 리그 기록인 것처럼 왜곡하지 마."
                )
            else:
                real_data = fetch_pl_scorers(player_name=player_name, team_name=team1)
                sys_prompt = "너는 EPL 전문 해설위원이야. 제공된 [GOAL API 데이터]를 바탕으로 득점, 도움, 공격포인트(attack_points = 골+도움 합계)를 정확히 비교해서 한국어로 알려줘."
        else:
            real_data = fetch_pl_scorers(player_name="", team_name=team1)
            sys_prompt = (
                "너는 EPL 전문 해설위원이야. 제공된 [GOAL API 데이터]를 바탕으로 득점, 도움, 공격포인트(attack_points = 골+도움 합계)를 정확히 비교해서 한국어로 알려줘. "
                "공격포인트 순위 질문 시에는 반드시 attack_points가 가장 높은 선수를 기준으로 답변해야 해. "
                "만약 top_scorers가 비어 있고 note가 있다면 해당 안내 내용을 그대로 충실히 전달해줘."
            )

    # 6. 선수 프로필 및 신체 스펙 질문 (팀별 스펙 필터링 + 다중 선수 지원)
    elif intent == "PLAYER_PROFILE":
        spec_cat = intent_data.get("spec_category")
        player_list = _split_player_names(player_name)
        if spec_cat in ["youngest", "oldest", "tallest", "shortest"]:
            real_data = get_player_spec_ranking(spec_cat, top_n=3, team_name=team1)
            sys_prompt = (
                "너는 EPL 전문 해설위원이야. 제공된 프리미어리그(또는 특정 구단) 선수 스펙 순위 데이터를 바탕으로 "
                "순위와 선수명, 소속팀, 나이/키 등을 자연스럽고 정확하게 한국어로 답변해줘."
            )
        elif len(player_list) >= 2:
            real_data = {
                "comparison_profiles": [
                    get_player_profile(p) or fetch_player_personal_stats(p)
                    for p in player_list
                ]
            }
            sys_prompt = "너는 EPL 전문 해설위원이야. 제공된 선수들의 실제 소속팀, 나이, 키, 포지션 등 프로필 데이터를 비교하여 친절하고 정확하게 한국어로 안내해줘."
        elif player_name:
            prof = get_player_profile(player_name)
            if prof:
                real_data = prof
                sys_prompt = "너는 EPL 전문 해설위원이야. 제공된 선수의 실제 소속팀, 나이, 생년, 키, 등번호, 포지션 등 프로필 데이터를 바탕으로 친절하고 정확하게 한국어로 안내해줘."
            else:
                real_data = fetch_player_personal_stats(player_name)
                sys_prompt = "너는 EPL 전문 해설위원이야. 제공된 선수의 실제 정보(또는 프리미어리그 비소속 안내)를 왜곡 없이 정확하게 한국어로 설명해줘."
        else:
            real_data = {}
            sys_prompt = ""

    if not real_data or not any(real_data.values()):
        return {
            "answer": (
                f"요청하신 {team1 or player_name or '프리미어리그'} 관련 최신"
                " 데이터를 찾을 수 없습니다."
            ),
            "sources": [],
        }

    season_guide = (
        "\n\n[중요 지침]:\n"
        "- 현재 시점은 '2026-2027 프리미어리그 시즌(2026년)'입니다.\n"
        "- 시즌을 언급할 때는 반드시 '2026-2027 시즌' 또는 '이번 시즌'으로 표현하고, 과거 시즌으로 절대 왜곡하지 마세요.\n"
        "- 선수명과 구단명은 [데이터]에 제공된 공식 한글 표기(예: '엘링 홀란')를 임의로 번역하거나 바꾸지 말고 그대로 사용하세요."
    )
    sys_prompt += season_guide

    user_prompt = f"[현재 기준]: 2026-2027 프리미어리그 시즌 (2026년)\n질문: {user_query}\n\n[데이터]:\n{json.dumps(real_data, ensure_ascii=False)}"

    answer_res = client.chat.completions.create(
        model="gpt-4.1-mini",
        messages=[
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_prompt},
        ],
    )
    return {
        "answer": answer_res.choices[0].message.content,
        "sources": [real_data],
    }


if __name__ == "__main__":
    test_queries = [
        "현재 프리미어리그 득점 순위?",
    ]

    for q in test_queries:
        print(f"\n[질문]: {q}")
        res = process_ai_search(q)
        print(f"[답변]:\n{res['answer']}")
