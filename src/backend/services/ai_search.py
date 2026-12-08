"""
EPL AI 검색 메인 서비스
- epl_players.csv (402명 선수 기준명) 및 Goal API 2026-2027 실시간 축구 데이터 연동
- 사전 인덱싱 + 다중 토큰 정밀 스코어링 매칭을 통한 외래어/오타 자동 해결
- OpenAI GPT-4.1-mini 기반 RAG 파이프라인 (2026-2027 EPL 실데이터 전용)
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import difflib
from functools import lru_cache, wraps
import json
import os
import re
import time
import unicodedata
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo
from dotenv import load_dotenv
from openai import OpenAI
import pandas as pd
import requests

KST = ZoneInfo("Asia/Seoul")


# 환경 변수, 클라이언트, CSV 사전 인덱싱
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
for env_path in (os.path.join(ROOT_DIR, ".env"), os.path.join(ROOT_DIR, "..", ".env")):
    load_dotenv(env_path)
load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_MODEL = "gpt-4.1-mini"
client = OpenAI(api_key=OPENAI_API_KEY, timeout=40.0) if OPENAI_API_KEY else None

# 내 환경(GOAL_API_KEY) + 팀 공용 환경(AI_API_KEY) 모두 호환
GOAL_API_KEY = (os.getenv("GOAL_API_KEY") or os.getenv("AI_API_KEY") or "").strip()
GOAL_BASE_URL = os.getenv("GOAL_API_URL", "https://api.goal-api.com/v1")
GOAL_HEADERS = {"Authorization": f"Bearer {GOAL_API_KEY}"}
REQUEST_TIMEOUT = 20

EPL_ONLY_GUIDE = (
    "저는 2026-2027 프리미어리그(EPL) 데이터 전용 AI입니다. "
    "현재 EPL 소속 구단 및 선수의 경기 일정, 라이브 경기, 순위, 경기 결과·상세 리포트, "
    "득점·도움·세부 스탯 순위, 구단 감독·홈구장·부상자, 승부 예측, 선수 프로필에 대해 물어봐 주세요!"
)

SEASON_GUIDE = (
    "\n\n[중요 지침]:\n"
    "- 현재 시점은 '2026-2027 프리미어리그 시즌(2026년)'입니다.\n"
    "- 시즌을 언급할 때는 반드시 '2026-2027 시즌' 또는 '이번 시즌'으로 표현하고, 과거 시즌으로 절대 왜곡하지 마세요.\n"
    "- 선수명과 구단명은 [데이터]에 제공된 공식 한글 표기(예: '엘링 홀란')를 임의로 번역하거나 바꾸지 말고 그대로 사용하세요.\n"
    "- 반드시 제공된 [데이터]에 있는 사실과 수치만 근거로 답변하세요. [데이터]에 없는 정보(연봉, 이적료, 중계 방송사 등)는 절대 추측하거나 지어내지 말고 해당 정보가 제공되지 않았다고 정직하게 안내하세요.\n\n"
    "[답변 작성 형식 — 가독성 최우선]:\n"
    "- 긴 줄글 나열 금지! 아래 구조로 한눈에 읽히게 Markdown으로 정리하세요.\n"
    "1. 첫 줄은 핵심 결론을 담은 짧은 소제목(`### ...`)으로 시작하고, 바로 아래 1~2문장으로 핵심 요약을 제시하세요.\n"
    "2. 순위표, 득점·도움·스탯 순위, 경기 일정, 경기 결과, 선수 명단처럼 목록형 데이터는 반드시 깔끔한 **Markdown 표(`| ... |`)**로 정리하고, 표 안의 선수명·구단명은 괄호 영문명을 생략해 한글명만 간결하게 적으세요(예: '엘링 홀란', '맨체스터 시티').\n"
    "3. 분석·승부 예측·빅매치 추천·구단 정보·경기 리포트·선수 프로필은 핵심 포인트를 **`**01. 소제목**`**, **`**02. 소제목**`**, **`**03. 소제목**`** 형식으로 나눠 각 1~2문장씩 실제 수치를 굵게(`**...**`) 강조해 설명하세요.\n"
    "4. 표로 정리한 경우에도 표 아래에 핵심 포인트 2~3개(`**01.**`, `**02.**`)로 간단히 짚어주고, 불필요한 인사말이나 마무리 멘트('추가 질문 있으면 말씀해 주세요' 등)는 생략하세요.\n"
    "5. `<br>`, `<b>` 같은 HTML 태그는 절대 사용하지 마세요. 표 셀 안에 여러 항목을 적을 때는 ` / `로 구분하세요."
)

# CSV 로드 (src/backend/database 우선, develop 호환 경로 포함)
CSV_CANDIDATES = [
    os.path.join(ROOT_DIR, "src", "backend", "database", "epl_players.csv"),
    os.path.join(ROOT_DIR, "backend", "database", "epl_players.csv"),
    os.path.join(os.path.dirname(__file__), "..", "database", "epl_players.csv"),
]
CSV_PATH = next((p for p in CSV_CANDIDATES if os.path.exists(p)), CSV_CANDIDATES[0])
players_df = pd.read_csv(CSV_PATH) if os.path.exists(CSV_PATH) else pd.DataFrame()


# 공통 유틸리티 (텍스트 정규화, HTTP/LLM 래퍼, 시차 변환)
_LATIN_REPLACEMENTS = {
    "ø": "o", "Ø": "o",
    "æ": "ae", "Æ": "ae",
    "ß": "ss",
    "đ": "d", "Đ": "d",
    "ł": "l", "Ł": "l",
}


# 라틴 악센트/특수문자 제거 (한글 음절 가-힣은 자모 분해 없이 보존)
def _normalize_text(text: str) -> str:
    if not text:
        return ""
    for src, dst in _LATIN_REPLACEMENTS.items():
        text = text.replace(src, dst)
    out_chars = []
    for ch in text:
        if "\uac00" <= ch <= "\ud7a3":
            out_chars.append(ch)
        else:
            decomposed = unicodedata.normalize("NFKD", ch)
            out_chars.extend(c for c in decomposed if not unicodedata.combining(c))
    cleaned = re.sub(r"[^0-9a-zA-Z가-힣\s]", " ", "".join(out_chars).lower())
    return re.sub(r"\s+", " ", cleaned).strip()


# Goal API 공통 GET 래퍼 (20초 타임아웃 + 일시 지연/오류 시 1회 자동 재시도)
def _goal_get(path: str, params: Optional[Dict[str, Any]] = None, default: Any = None) -> Any:
    for attempt in range(2):
        try:
            res = requests.get(
                f"{GOAL_BASE_URL}{path}",
                headers=GOAL_HEADERS,
                params=params,
                timeout=REQUEST_TIMEOUT,
            )
            if res.status_code == 200:
                return res.json().get("data", default)
            if res.status_code not in (429, 500, 502, 503, 504):
                break
        except requests.RequestException:
            pass
        if attempt == 0:
            time.sleep(0.5)
    return default


# OpenAI Chat Completions 공통 호출 래퍼
def _call_llm(sys_prompt: str, user_prompt: str, json_mode: bool = False) -> str:
    kwargs: Dict[str, Any] = {
        "model": OPENAI_MODEL,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    res = client.chat.completions.create(**kwargs)
    content = res.choices[0].message.content or ""
    if not json_mode:
        content = re.sub(r"<br\s*/?>", " / ", content, flags=re.IGNORECASE)
        content = re.sub(r"</?(?:b|strong)>", "**", content, flags=re.IGNORECASE)
    return content

# UTC ISO 문자열 -> KST(UTC+9) datetime 변환
def _utc_to_kst(kickoff_utc: str) -> Optional[datetime]:
    if not kickoff_utc:
        return None
    try:
        return datetime.fromisoformat(kickoff_utc.replace("Z", "+00:00")) + timedelta(hours=9)
    except ValueError:
        return None


# YYYY-MM-DD 형식 날짜 검증 (잘못된 날짜 문자열 방어)
def _sanitize_date(val: Optional[str]) -> Optional[str]:
    if not val:
        return None
    s = str(val).strip()[:10]
    try:
        datetime.strptime(s, "%Y-%m-%d")
        return s
    except ValueError:
        return None


# 빈 값(None/빈 컬렉션)은 캐시하지 않는 TTL 캐시 데코레이터 (일시적 네트워크 장애 캐시 오염 방지)
def _ttl_cache(ttl_seconds: int = 600):
    def decorator(func):
        cache: Dict[str, Any] = {"value": None, "expires": 0.0}

        @wraps(func)
        def wrapper():
            now = time.monotonic()
            if cache["value"] is not None and now < cache["expires"]:
                return cache["value"]
            val = func()
            if val:
                cache["value"] = val
                cache["expires"] = now + ttl_seconds
            return val

        def cache_clear():
            cache["value"] = None
            cache["expires"] = 0.0

        wrapper.cache_clear = cache_clear
        return wrapper

    return decorator


def _non_epl_team_error(team_name: str) -> Dict[str, Any]:
    return {
        "error": "NON_EPL_TEAM",
        "team": team_name,
        "message": f"{team_name}은(는) 2026-2027 프리미어리그(EPL) 소속 구단이 아닙니다.",
    }


def _epl_only_response(intent: str, prefix: str = "") -> Dict[str, Any]:
    msg = f"{prefix}\n{EPL_ONLY_GUIDE}" if prefix else EPL_ONLY_GUIDE
    return {"intent": intent, "answer": msg, "sources": []}


# 이름 순서가 다른 동일 선수('Pedro Joao' vs 'Joao Pedro')도 같은 키로 병합
def _player_merge_key(name: str) -> str:
    return " ".join(sorted(_normalize_text(name).split()))


def _split_player_names(player_name: str) -> List[str]:
    if not player_name:
        return []
    return [p.strip() for p in re.split(r"[,/&]| vs ", player_name) if p.strip()]


# 선수 / 구단 사전 인덱싱 및 정밀 매칭
def _build_csv_indexes():
    player_index = []
    team_index = []
    if players_df.empty:
        return player_index, team_index

    for row in players_df.to_dict(orient="records"):
        ko_norm = _normalize_text(str(row["player_ko"]))
        en_norm = _normalize_text(str(row["player_en"]))
        ko_tokens = ko_norm.split()
        en_tokens = en_norm.split()
        player_index.append({
            "row": row,
            "ko_nospace": ko_norm.replace(" ", ""),
            "en_nospace": en_norm.replace(" ", ""),
            "ko_tokens": ko_tokens,
            "en_tokens": en_tokens,
            "all_tokens": ko_tokens + en_tokens,
        })

    for row in players_df[["team", "team_ko"]].drop_duplicates().to_dict(orient="records"):
        t_en = str(row["team"])
        t_ko = str(row["team_ko"])
        team_index.append((
            t_en,
            _normalize_text(t_en).replace(" ", ""),
            _normalize_text(t_ko).replace(" ", ""),
        ))
    return player_index, team_index


_PLAYER_INDEX, _TEAM_INDEX = _build_csv_indexes()

_TEAM_ACRONYMS = {
    "맨유": "Manchester Utd",
    "맨시티": "Manchester City",
    "스퍼스": "Tottenham Hotspur",
    "아스널": "Arsenal",
    "아스날": "Arsenal",
    "애스턴 빌라": "Aston Villa",
    "아스톤 빌라": "Aston Villa",
    "브라이튼": "Brighton & Hove Albion",
    "브라이턴": "Brighton & Hove Albion",
    "에버튼": "Everton",
    "에버턴": "Everton",
    "풀럼": "Fulham",
    "풀햄": "Fulham",
    "브렌트포드": "Brentford",
    "브렌트퍼드": "Brentford",
    "브랜트퍼드": "Brentford",
    "크리스탈 팰리스": "Crystal Palace",
    "크리스털 팰리스": "Crystal Palace",
    "선더랜드": "Sunderland",
    "선덜랜드": "Sunderland",
    "코번트리": "Coventry City",
    "코벤트리": "Coventry City",
    "헐": "Hull City",
    "헐 시티": "Hull City",
    "리즈": "Leeds United",
    "입스위치": "Ipswich Town",
    "노팅엄": "Nottingham Forest",
    "본머스": "AFC Bournemouth",
}


# 402명 선수 기준명 정밀 매칭
@lru_cache(maxsize=512)
def find_player_in_csv(query: str) -> Optional[Dict[str, Any]]:
    if not query or not _PLAYER_INDEX:
        return None

    q_norm = _normalize_text(query)
    if len(q_norm) < 2:
        return None

    q_nospace = q_norm.replace(" ", "")
    q_tokens = q_norm.split()
    is_korean = bool(re.search(r"[가-힣]", q_norm))
    if is_korean:
        single_threshold = 0.72 if len(q_norm) >= 3 else 0.78
    else:
        # 영어 단음절/5자 이하 이름은 1글자 차이로 타 선수 오매칭 방지 (예: Pedri != Pedro)
        single_threshold = 0.90 if len(q_nospace) <= 5 else 0.84

    best_row = None
    best_score = 0.0

    for item in _PLAYER_INDEX:
        ko_ns = item["ko_nospace"]
        en_ns = item["en_nospace"]

        # 전체 이름 정확 일치
        if q_nospace == ko_ns or q_nospace == en_ns:
            return item["row"]

        # 다중 단어 쿼리
        if len(q_tokens) >= 2:
            if len(q_nospace) >= 3 and (q_nospace in ko_ns or q_nospace in en_ns):
                if 0.96 > best_score:
                    best_score, best_row = 0.96, item["row"]
                continue

            for cand_tokens in (item["ko_tokens"], item["en_tokens"]):
                if not cand_tokens:
                    continue
                token_scores = [
                    (1.0 if qt in cand_tokens else 0.0) if len(qt) == 1
                    else max(difflib.SequenceMatcher(None, qt, ct).ratio() for ct in cand_tokens)
                    for qt in q_tokens
                ]
                if min(token_scores) >= 0.60:
                    avg_score = sum(token_scores) / len(token_scores)
                    if avg_score >= 0.72 and avg_score > best_score:
                        best_score, best_row = avg_score, item["row"]
        else:
            # 단일 단어 쿼리
            if q_norm in item["all_tokens"]:
                if 0.95 > best_score:
                    best_score, best_row = 0.95, item["row"]
                continue

            cand_pool = [t for t in item["all_tokens"] if len(t) >= 2]
            if len(q_nospace) >= 4:
                cand_pool.extend([ko_ns, en_ns])
            if cand_pool:
                sim = max(difflib.SequenceMatcher(None, q_nospace, ct).ratio() for ct in cand_pool)
                if sim >= single_threshold and sim > best_score:
                    best_score, best_row = sim, item["row"]

    return best_row


def _canon_team(t_en: str) -> str:
    low = t_en.lower()
    if "manchester" in low and ("utd" in low or "united" in low):
        return "Manchester Utd"
    return t_en


# 프리미어리그 20개 구단 공식 명칭 정규화
@lru_cache(maxsize=256)
def normalize_pl_team_name(name: str) -> str:
    if not name:
        return ""
    stripped = name.strip()
    if stripped in _TEAM_ACRONYMS:
        return _TEAM_ACRONYMS[stripped]

    clean = _normalize_text(stripped).replace(" ", "")
    if not clean or not _TEAM_INDEX:
        return stripped

    # 정확 일치
    for t_en, en_c, ko_c in _TEAM_INDEX:
        if clean == en_c or clean == ko_c:
            return _canon_team(t_en)

    # 부분 포함 일치 (영어 2글자 'fc' 등 일반 접두어 오매칭 방지)
    is_korean = bool(re.search(r"[가-힣]", clean))
    min_partial = 2 if is_korean else 3
    if len(clean) >= min_partial:
        for t_en, en_c, ko_c in _TEAM_INDEX:
            if (en_c and (clean in en_c or en_c in clean)) or (ko_c and (clean in ko_c or ko_c in clean)):
                return _canon_team(t_en)

    # 발음 오타 유사도 매칭 (비-EPL '레스터시티' -> '맨체스터시티' 오매칭 방지 위해 0.80 기준 적용)
    team_map = {}
    for t_en, en_c, ko_c in _TEAM_INDEX:
        if ko_c:
            team_map[ko_c] = t_en
        if en_c:
            team_map[en_c] = t_en
    matches = difflib.get_close_matches(clean, team_map.keys(), n=1, cutoff=0.80)
    return _canon_team(team_map[matches[0]]) if matches else stripped


# 두 구단명이 같은 EPL 구단인지 양방향 판별
def is_same_team(name1: str, name2: str) -> bool:
    if not name1 or not name2:
        return False
    c1 = _normalize_text(normalize_pl_team_name(name1)).replace(" ", "")
    c2 = _normalize_text(normalize_pl_team_name(name2)).replace(" ", "")
    if not c1 or not c2:
        return False
    if c1 == c2:
        return True
    if "manchester" in c1 and "manchester" in c2:
        return ("city" in c1 and "city" in c2) or (
            ("utd" in c1 or "united" in c1) and ("utd" in c2 or "united" in c2)
        )
    return (len(c1) >= 4 and c1 in c2) or (len(c2) >= 4 and c2 in c1)


# Goal API TTL 캐시 (빈 결과는 캐시하지 않아 일시 장애 시 영구 오염 방지)
@_ttl_cache(ttl_seconds=3600)
def get_premier_league_id() -> Optional[str]:
    leagues = _goal_get("/leagues", params={"search": "Premier League"}, default=[])
    for lg in leagues:
        if lg.get("countryName") == "England" or lg.get("name") == "Premier League":
            return lg.get("id")
    return None


# EPL 20개 구단 카탈로그 캐싱 (1시간 TTL)
@_ttl_cache(ttl_seconds=3600)
def get_pl_team_catalog() -> tuple:
    pl_id = get_premier_league_id()
    if not pl_id:
        return ()
    rows = _goal_get(f"/standings/{pl_id}", default=[])
    return tuple(
        (r.get("teamId"), r.get("teamName", ""))
        for r in rows
        if r.get("teamId") and r.get("teamName")
    )


# 순위표 / 리그 경기 결과 공용 캐싱 (5분 TTL: 승부예측·상세리포트 중복 API 호출 제거)
@_ttl_cache(ttl_seconds=300)
def _get_pl_standings_raw() -> list:
    pl_id = get_premier_league_id()
    return _goal_get(f"/standings/{pl_id}", default=[]) if pl_id else []


# 2026-2027 시즌 경기 결과만 필터링 (지난 시즌 2025-26 경기 결과 혼입 방지)
@_ttl_cache(ttl_seconds=300)
def _get_pl_results_raw() -> list:
    pl_id = get_premier_league_id()
    if not pl_id:
        return []
    rows = _goal_get(f"/results/league/{pl_id}", params={"limit": 200}, default=[])
    return [
        m for m in rows
        if str(m.get("kickoffUtc") or m.get("matchDate") or "")[:10] >= "2026-07-01"
    ]


# EPL 20개 구단 전체 기본 정보(감독/홈구장/창단연도) 병렬 캐싱 (1시간 TTL)
@_ttl_cache(ttl_seconds=3600)
def get_pl_all_team_infos() -> tuple:
    catalog = get_pl_team_catalog()
    if not catalog:
        return ()

    def _fetch_one(item):
        tid, api_name = item
        td = _goal_get(f"/teams/{tid}", default={}) or {}
        coaches = [c.get("name") for c in (td.get("coaches") or []) if c.get("name")]
        return {
            "team": td.get("name") or api_name,
            "coach": coaches if coaches else ["감독 정보 미등록"],
            "founded": td.get("founded"),
            "stadium": td.get("venueName"),
            "city": td.get("venueCity"),
            "capacity": td.get("venueCapacity"),
        }

    with ThreadPoolExecutor(max_workers=10) as executor:
        return tuple(executor.map(_fetch_one, catalog))


_NON_EPL_CLUB_KEYWORDS = (
    "레알 마드리드", "레알마드리드", "바르셀로나", "바르사", "바이에른", "뮌헨",
    "파리 생제르맹", "psg", "유벤투스", "ac 밀란", "ac밀란", "인터 밀란", "인터밀란",
    "인테르", "나폴리", "도르트문트", "아틀레티코", "세비야", "벤피카", "포르투",
    "아약스", "셀틱", "인터 마이애미", "알 나스르", "알 힐랄",
    "울버햄튼", "울버햄프턴", "웨스트햄", "레스터", "번리", "사우샘프턴",
    "real madrid", "barcelona", "bayern", "juventus", "milan", "dortmund",
    "atletico", "burnley", "west ham", "wolves", "wolverhampton", "leicester",
)
_LEAGUE_WIDE_KEYWORDS = (
    "프리미어리그", "epl", "리그 전체", "전체 순위", "리그 순위",
    "이번 주 빅매치", "이번주 빅매치", "우승 경쟁", "득점왕", "도움왕",
)


_GENERIC_EN_CLUB_WORDS = {"fc", "afc", "city", "united", "town", "albion", "hove", "forest", "hull"}


# 질문 안에 이미 특정 구단명(EPL/비-EPL)이나 리그 전체 키워드가 명시되어 있는지 판별
def query_has_explicit_scope(query_text: str) -> bool:
    if not query_text:
        return False
    q_low = query_text.lower()
    q_ns = _normalize_text(query_text).replace(" ", "")
    if any(k in q_low for k in _LEAGUE_WIDE_KEYWORDS):
        return True
    if any(k in q_low for k in _NON_EPL_CLUB_KEYWORDS):
        return True
    for alias in _TEAM_ACRONYMS:
        alias_ns = alias.replace(" ", "")
        if len(alias_ns) >= 2 and alias_ns in q_ns:
            return True
    for en_raw, en_c, ko_c in _TEAM_INDEX:
        if (ko_c and len(ko_c) >= 2 and ko_c in q_ns) or (en_c and len(en_c) >= 4 and en_c in q_ns):
            return True
        for tok in _normalize_text(en_raw).split():
            if len(tok) >= 5 and tok not in _GENERIC_EN_CLUB_WORDS and tok in q_low:
                return True
    return False


def get_pl_team_ids() -> set:
    return {tid for tid, _ in get_pl_team_catalog()}


# 입력 팀명을 Goal API EPL 구단으로 해석 (비-EPL이면 None)
def resolve_pl_team(name: str) -> Optional[Dict[str, str]]:
    if not name:
        return None
    norm = normalize_pl_team_name(name)
    for tid, api_name in get_pl_team_catalog():
        if is_same_team(norm, api_name):
            return {"team_id": tid, "api_name": api_name, "norm_name": norm}
    return None


# 최신 /top-scorers(limit=100)를 선수 병합 키로 캐싱 (10분 TTL)
@_ttl_cache(ttl_seconds=600)
def get_pl_top_scorers_map() -> Dict[str, Dict[str, Any]]:
    pl_id = get_premier_league_id()
    if not pl_id:
        return {}
    rows = _goal_get(f"/leagues/{pl_id}/top-scorers", params={"limit": 100}, default=[])
    result: Dict[str, Dict[str, Any]] = {}
    for s in rows:
        raw_name = s.get("playerName", "")
        if not raw_name:
            continue
        m_row = find_player_in_csv(raw_name)
        key = _player_merge_key(str(m_row["player_en"]) if m_row else raw_name)
        result[key] = {
            "raw_name": raw_name,
            "team_name": s.get("teamName", ""),
            "goals": int(s.get("goals") or 0),
            "assists": int(s.get("assists") or 0),
            "csv_row": m_row,
        }
    return result


# EPL 20개 구단 전 선수 스탯(/teams/{id}/players), 최신 /top-scorers 병합 캐싱 (10분 TTL)
@_ttl_cache(ttl_seconds=600)
def get_pl_all_player_stats() -> tuple:
    catalog = get_pl_team_catalog()
    if not catalog:
        return ()

    merged: Dict[str, Dict[str, Any]] = {}

    def _fetch_team_players(item):
        tid, api_team = item
        return [(p, api_team) for p in _goal_get(f"/teams/{tid}/players", default=[])]

    with ThreadPoolExecutor(max_workers=10) as executor:
        for team_rows in executor.map(_fetch_team_players, catalog):
            for p, api_team in team_rows:
                raw_name = p.get("name", "")
                if not raw_name:
                    continue
                m_row = find_player_in_csv(raw_name)
                key = _player_merge_key(str(m_row["player_en"]) if m_row else raw_name)
                g = int(p.get("goals") or 0)
                a = int(p.get("assists") or 0)
                yc = int(p.get("yellowCards") or 0)
                rc = int(p.get("redCards") or 0)
                merged[key] = {
                    "player": f"{m_row['player_ko']} ({m_row['player_en']})" if m_row else raw_name,
                    "player_en": str(m_row["player_en"]) if m_row else raw_name,
                    "player_ko": str(m_row["player_ko"]) if m_row else raw_name,
                    "team": f"{m_row['team_ko']} ({m_row['team']})" if m_row else api_team,
                    "api_team": api_team,
                    "position": str(m_row["position"]) if m_row else str(p.get("type") or ""),
                    "injured": str(p.get("injured") or "No").lower() == "yes",
                    "matches_played": int(p.get("matchPlayed") or 0),
                    "goals": g,
                    "assists": a,
                    "attack_points": g + a,
                    "rating": float(p.get("rating") or 0) if p.get("rating") else 0.0,
                    "shots_total": int(p.get("shotsTotal") or 0),
                    "key_passes": int(p.get("keyPasses") or 0),
                    "passes": int(p.get("passes") or 0),
                    "passes_accuracy": int(p.get("passesAccuracy") or 0),
                    "tackles": int(p.get("tackles") or 0),
                    "interceptions": int(p.get("interceptions") or 0),
                    "clearances": int(p.get("clearances") or 0),
                    "saves": int(p.get("saves") or 0),
                    "dribble_succ": int(p.get("dribbleSucc") or 0),
                    "pen_scored": int(p.get("penScored") or 0),
                    "yellow_cards": yc,
                    "red_cards": rc,
                    "cards_total": yc + rc,
                }

    # 최신 /top-scorers로 골/도움 최신화 병합
    for key, s in get_pl_top_scorers_map().items():
        g, a, m_row = s["goals"], s["assists"], s["csv_row"]
        if key in merged:
            merged[key]["goals"] = max(merged[key]["goals"], g)
            merged[key]["assists"] = max(merged[key]["assists"], a)
            merged[key]["attack_points"] = merged[key]["goals"] + merged[key]["assists"]
        else:
            raw_name = s["raw_name"]
            merged[key] = {
                "player": f"{m_row['player_ko']} ({m_row['player_en']})" if m_row else raw_name,
                "player_en": str(m_row["player_en"]) if m_row else raw_name,
                "player_ko": str(m_row["player_ko"]) if m_row else raw_name,
                "team": f"{m_row['team_ko']} ({m_row['team']})" if m_row else s["team_name"],
                "api_team": s["team_name"],
                "position": str(m_row["position"]) if m_row else "",
                "injured": False,
                "matches_played": None,
                "goals": g,
                "assists": a,
                "attack_points": g + a,
                "rating": 0.0,
                "shots_total": 0,
                "key_passes": 0,
                "passes": 0,
                "passes_accuracy": 0,
                "tackles": 0,
                "interceptions": 0,
                "clearances": 0,
                "saves": 0,
                "dribble_succ": 0,
                "pen_scored": 0,
                "yellow_cards": 0,
                "red_cards": 0,
                "cards_total": 0,
            }

    return tuple(merged.values())


# 도메인별 데이터 조회 함수 (프로필, 일정, 순위, 결과, 득점/도움, 예측)
# 선수 프로필 조회 (나이, 키, 생년, 등번호, 포지션, 소속 클럽)
def get_player_profile(name: str) -> Dict[str, Any]:
    r = find_player_in_csv(name)
    if not r:
        return {}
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

# 리그(또는 특정 구단) 선수 신체 스펙 랭킹 조회
def get_player_spec_ranking(category: str, top_n: int = 3, team_name: str = "") -> Dict[str, Any]:
    if players_df.empty:
        return {}

    df = players_df
    scope_label = "프리미어리그 전체"
    if team_name:
        team_mask = (
            df["team"].apply(lambda t: is_same_team(str(t), team_name))
            | df["team_ko"].apply(lambda t: is_same_team(str(t), team_name))
        )
        df = df[team_mask]
        if df.empty:
            return _non_epl_team_error(team_name)
        scope_label = f"{df.iloc[0]['team_ko']} ({df.iloc[0]['team']})"

    spec_map = {
        "youngest": ("age", True, "최연소 선수 (나이가 가장 어린 선수)"),
        "oldest": ("age", False, "최연장 선수 (나이가 가장 많은 선수)"),
        "tallest": ("height_cm", False, "최장신 선수 (키가 가장 큰 선수)"),
        "shortest": ("height_cm", True, "최단신 선수 (키가 가장 작은 선수)"),
    }
    if category not in spec_map:
        return {}

    col, asc, desc = spec_map[category]
    sub = df.dropna(subset=[col]).sort_values(by=col, ascending=asc).head(top_n)
    return {
        "scope": scope_label,
        "category": category,
        "description": f"{scope_label} {desc}",
        "ranking": [
            {
                "rank": idx + 1,
                "player": f"{r['player_ko']} ({r['player_en']})",
                "team": f"{r['team_ko']} ({r['team']})",
                "age": (
                    f"{int(r['age'])}세 ({int(r['birth_year'])}년생)"
                    if pd.notna(r["age"]) and pd.notna(r["birth_year"])
                    else "-"
                ),
                "height": f"{int(r['height_cm'])}cm" if pd.notna(r["height_cm"]) else "-",
                "position": r["position"],
                "number": f"{int(r['number'])}번" if pd.notna(r["number"]) else "-",
            }
            for idx, r in enumerate(sub.to_dict(orient="records"))
        ],
    }


def _detect_position_filter(user_query: str) -> str:
    q = user_query.lower()
    if any(k in q for k in ("공격수", "스트라이커", "포워드", "윙어")) or re.search(r"\bfw\b", q):
        return "FW"
    if any(k in q for k in ("미드필더", "미들", "중원")) or re.search(r"\bmf\b", q):
        return "MF"
    if any(k in q for k in ("수비수", "센터백", "풀백", "수비")) or re.search(r"\bdf\b", q):
        return "DF"
    if any(k in q for k in ("골키퍼", "키퍼")) or re.search(r"\bgk\b", q):
        return "GK"
    return ""


def get_team_roster(team_name: str, position: str = "") -> Dict[str, Any]:
    """특정 EPL 구단의 전체 선수 명단 또는 포지션별(FW/MF/DF/GK) 선수 목록 조회 (CSV 기반)"""
    if not team_name or players_df.empty:
        return {}

    team_mask = (
        players_df["team"].apply(lambda t: is_same_team(str(t), team_name))
        | players_df["team_ko"].apply(lambda t: is_same_team(str(t), team_name))
    )
    df = players_df[team_mask]
    if df.empty:
        return _non_epl_team_error(team_name)

    team_label = f"{df.iloc[0]['team_ko']} ({df.iloc[0]['team']})"
    if position:
        df = df[df["position"].str.upper() == position.upper()]

    pos_labels = {"FW": "공격수(FW)", "MF": "미드필더(MF)", "DF": "수비수(DF)", "GK": "골키퍼(GK)"}
    return {
        "team": team_label,
        "position_filter": pos_labels.get(position.upper(), "전체 선수단"),
        "count": len(df),
        "players": [
            {
                "player": f"{r['player_ko']} ({r['player_en']})",
                "position": r["position"],
                "number": f"{int(r['number'])}번" if pd.notna(r["number"]) else "-",
                "age": f"{int(r['age'])}세" if pd.notna(r["age"]) else "-",
                "height": f"{int(r['height_cm'])}cm" if pd.notna(r["height_cm"]) else "-",
                "country": r["country"],
            }
            for r in df.sort_values(by=["position", "number"]).to_dict(orient="records")
        ],
    }


def _format_fixture(f: Dict[str, Any], search_from: str, search_to: str, official_team: str = "", t2_api: str = "") -> Optional[Dict[str, Any]]:
    kst_dt = _utc_to_kst(f.get("kickoffUtc", ""))
    if not kst_dt or not (search_from <= kst_dt.strftime("%Y-%m-%d") <= search_to):
        return None
    home, away = f.get("homeTeamName", ""), f.get("awayTeamName", "")
    if t2_api and not (is_same_team(home, t2_api) or is_same_team(away, t2_api)):
        return None
    entry = {
        "status": "예정",
        "date": kst_dt.strftime("%Y-%m-%d %H:%M KST"),
        "match": f"{home} vs {away}",
        "home_team": home,
        "away_team": away,
        "tournament": "Premier League",
    }
    if official_team:
        entry["venue"] = f"{official_team} 기준 {'홈' if is_same_team(official_team, home) else '원정'}"
    return entry


def fetch_pl_schedule(
    team_name: str = "",
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    team2: str = "",
) -> Dict[str, Any]:
    # 프리미어리그 경기 일정 조회 (KST 변환, 양방향 팀명 매칭, 두 팀 맞대결 일정 지원)
    pl_id = get_premier_league_id()
    if not pl_id:
        return {}

    today_kst = datetime.now().strftime("%Y-%m-%d")
    search_from = date_from or today_kst
    if date_to:
        search_to = date_to
    elif team_name and team2:
        search_to = "2027-06-30"
    elif team_name:
        search_to = (datetime.now() + timedelta(days=45)).strftime("%Y-%m-%d")
    else:
        search_to = (datetime.now() + timedelta(days=14)).strftime("%Y-%m-%d")

    matches: List[Dict[str, Any]] = []

    # 특정 팀 일정 조회
    if team_name:
        t1_info = resolve_pl_team(team_name)
        if not t1_info:
            return _non_epl_team_error(team_name)
        t2_info = resolve_pl_team(team2) if team2 else None
        if team2 and not t2_info:
            return _non_epl_team_error(team2)

        tid, official_team = t1_info["team_id"], t1_info["api_name"]
        t2_api = t2_info["api_name"] if t2_info else ""

        # 과거 날짜 범위 포함 시 종료 경기도 함께 수집
        if search_from < today_kst:
            for m in _goal_get(f"/teams/{tid}/results", params={"limit": 100}, default=[]):
                if m.get("leagueId") != pl_id:
                    continue
                kst_dt = _utc_to_kst(m.get("kickoffUtc", ""))
                m_date = kst_dt.strftime("%Y-%m-%d") if kst_dt else str(m.get("matchDate", ""))[:10]
                if not (search_from <= m_date <= search_to):
                    continue
                home, away = m.get("homeTeamName", ""), m.get("awayTeamName", "")
                if t2_api and not (is_same_team(home, t2_api) or is_same_team(away, t2_api)):
                    continue
                matches.append({
                    "status": "종료",
                    "date": kst_dt.strftime("%Y-%m-%d %H:%M KST") if kst_dt else m.get("matchDate"),
                    "match": f"{home} {m.get('homeTeamScore')} : {m.get('awayTeamScore')} {away}",
                    "home_team": home,
                    "away_team": away,
                    "venue": f"{official_team} 기준 {'홈' if is_same_team(official_team, home) else '원정'}",
                    "tournament": "Premier League",
                })

        team_fixtures = _goal_get(f"/teams/{tid}/fixtures", params={"limit": 100}, default=[])
        if team_fixtures:
            for f in team_fixtures:
                if f.get("leagueId") != pl_id:
                    continue
                item = _format_fixture(f, search_from, search_to, official_team, t2_api)
                if item:
                    matches.append(item)
        else:
            # 팀 일정 엔드포인트 일시 실패 시 리그 전체 일정에서 해당 팀 경기 보조 조회
            try:
                fb_from = (datetime.strptime(search_from, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
                fb_to = (datetime.strptime(search_to, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
            except ValueError:
                fb_from, fb_to = today_kst, (datetime.now() + timedelta(days=45)).strftime("%Y-%m-%d")
            for f in _goal_get(
                "/fixtures",
                params={"leagueId": pl_id, "from": fb_from, "to": fb_to, "status": "SCHEDULED", "limit": 100},
                default=[],
            ):
                home, away = f.get("homeTeamName", ""), f.get("awayTeamName", "")
                if not (is_same_team(home, official_team) or is_same_team(away, official_team)):
                    continue
                item = _format_fixture(f, search_from, search_to, official_team, t2_api)
                if item:
                    matches.append(item)

        matches.sort(key=lambda x: x.get("date", ""))
        payload: Dict[str, Any] = {
            "team": official_team,
            "opponent": t2_api or None,
            "league": "Premier League",
            "period": f"{search_from} ~ {search_to}",
            "total_matches_found": len(matches),
            "season_matches": matches,
        }
        if t2_api:
            payload["note"] = (
                f"두 팀({official_team} vs {t2_api})의 맞대결 예정 일정입니다."
                if matches
                else f"조회 기간({search_from} ~ {search_to}) 내 {official_team}와 {t2_api}의 예정된 맞대결이 없습니다."
            )
        return payload

    # 리그 전체 일정 조회 (Goal API는 최신/먼 미래 날짜 우선 내림차순 + 기본 50건/최대 100건 제한 -> 35일 청크 + limit=100)
    try:
        start_dt = datetime.strptime(search_from, "%Y-%m-%d") - timedelta(days=1)
        end_dt = datetime.strptime(search_to, "%Y-%m-%d") + timedelta(days=1)
    except ValueError:
        start_dt = datetime.now() - timedelta(days=1)
        end_dt = datetime.now() + timedelta(days=15)

    seen_ids = set()
    cur_dt = start_dt
    while cur_dt <= end_dt:
        chunk_end = min(cur_dt + timedelta(days=35), end_dt)
        chunk_fixtures = _goal_get(
            "/fixtures",
            params={
                "leagueId": pl_id,
                "from": cur_dt.strftime("%Y-%m-%d"),
                "to": chunk_end.strftime("%Y-%m-%d"),
                "status": "SCHEDULED",
                "limit": 100,
            },
            default=[],
        )
        for f in chunk_fixtures:
            fid = f.get("id")
            if fid and fid in seen_ids:
                continue
            if fid:
                seen_ids.add(fid)
            item = _format_fixture(f, search_from, search_to)
            if item:
                matches.append(item)
        cur_dt = chunk_end + timedelta(days=1)

    matches.sort(key=lambda x: x.get("date", ""))

    return {
        "league": "Premier League",
        "period": f"{search_from} ~ {search_to}",
        "total_fixtures": len(matches),
        "fixtures": matches,
    }

# 프리미어리그 현재 순위표 조회
def fetch_pl_standings() -> Dict[str, Any]:
    rows = _get_pl_standings_raw()
    if not rows:
        return {}
    return {
        "league": "Premier League",
        "season": "2026-2027",
        "standings": [
            {
                "rank": str(row.get("overallLeaguePosition")),
                "team": row.get("teamName"),
                "points": str(row.get("overallLeaguePTS")),
                "played": str(row.get("overallLeaguePlayed")),
                "record": f"{row.get('overallLeagueW')}승 {row.get('overallLeagueD')}무 {row.get('overallLeagueL')}패",
                "goals_for": str(row.get("overallLeagueGF")),
                "goals_against": str(row.get("overallLeagueGA")),
                "home_record": f"{row.get('homeLeagueW')}승 {row.get('homeLeagueD')}무 {row.get('homeLeagueL')}패 (승점 {row.get('homeLeaguePTS')}, {row.get('homeLeagueGF')}득 {row.get('homeLeagueGA')}실)",
                "away_record": f"{row.get('awayLeagueW')}승 {row.get('awayLeagueD')}무 {row.get('awayLeagueL')}패 (승점 {row.get('awayLeaguePTS')}, {row.get('awayLeagueGF')}득 {row.get('awayLeagueGA')}실)",
                "promotion": row.get("overallPromotion") or "중위권",
            }
            for row in rows
        ],
    }


def fetch_pl_results(
    team_name: str = "",
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    team2: str = "",
) -> Dict[str, Any]:
    # 지난 경기 결과 조회 (KST 날짜 필터링 + 양방향 팀명 매칭 + 맞대결 필터 지원)
    pl_id = get_premier_league_id()
    if not pl_id:
        return {}

    t1_info = resolve_pl_team(team_name) if team_name else None
    if team_name and not t1_info:
        return _non_epl_team_error(team_name)
    t2_info = resolve_pl_team(team2) if team2 else None
    if team2 and not t2_info:
        return _non_epl_team_error(team2)

    official_team = t1_info["api_name"] if t1_info else ""
    official_team2 = t2_info["api_name"] if t2_info else ""

    matches = list(_get_pl_results_raw())
    if not matches:
        return {}
    matches.sort(key=lambda x: x.get("kickoffUtc", ""), reverse=True)

    team_filtered, date_filtered = [], []
    d_from = date_from or "2026-01-01"
    d_to = date_to or "2027-12-31"

    for m in matches:
        home, away = m.get("homeTeamName", ""), m.get("awayTeamName", "")
        if official_team and not (is_same_team(official_team, home) or is_same_team(official_team, away)):
            continue
        if official_team2 and not (is_same_team(official_team2, home) or is_same_team(official_team2, away)):
            continue

        kst_dt = _utc_to_kst(m.get("kickoffUtc", ""))
        kst_date = kst_dt.strftime("%Y-%m-%d") if kst_dt else str(m.get("matchDate", ""))[:10]
        entry = {
            "date_kst": kst_dt.strftime("%Y-%m-%d %H:%M KST") if kst_dt else m.get("matchDate"),
            "date_utc": m.get("matchDate"),
            "match": f"{home} {m.get('homeTeamScore')} : {m.get('awayTeamScore')} {away}",
            "home": home,
            "away": away,
            "home_score": m.get("homeTeamScore"),
            "away_score": m.get("awayTeamScore"),
            "status": "종료",
        }
        team_filtered.append(entry)
        if (date_from or date_to) and d_from <= kst_date <= d_to:
            date_filtered.append(entry)

    if date_from or date_to:
        period = f"{date_from or ''} ~ {date_to or ''}".strip(" ~")
        return {
            "team": official_team or "전체",
            "opponent": official_team2 or None,
            "requested_period_kst": period,
            "matches_in_requested_period": date_filtered,
            "note": (
                f"요청하신 한국시간(KST) 기준 {period} 기간의 경기 결과입니다."
                if date_filtered
                else f"요청하신 한국시간(KST) 기준 {period}에는 치러진 프리미어리그 경기가 없습니다. 아래 latest_results_reference는 가장 최근 경기 참고용입니다."
            ),
            "latest_results_reference": [] if date_filtered else team_filtered[:5],
        }

    return {
        "team": official_team or "전체",
        "opponent": official_team2 or None,
        "recent_results": team_filtered[:5] if official_team else team_filtered[:10],
    }

# 득점/도움/공격포인트/평점 순위 조회
def fetch_pl_scorers(player_name: str = "", team_name: str = "", sort_by: str = "goals") -> Dict[str, Any]:
    official_team = ""
    if team_name:
        t_info = resolve_pl_team(team_name)
        if not t_info:
            return _non_epl_team_error(team_name)
        official_team = t_info["api_name"]

    all_players = list(get_pl_all_player_stats())
    if not all_players:
        return {}

    if official_team:
        all_players = [
            p for p in all_players
            if is_same_team(official_team, p["api_team"]) or is_same_team(official_team, p["team"])
        ]

    if player_name:
        csv_row = find_player_in_csv(player_name)
        kws = (
            [_normalize_text(str(csv_row["player_en"])), _normalize_text(str(csv_row["player_ko"]))]
            if csv_row
            else [_normalize_text(player_name)]
        )
        all_players = [
            p for p in all_players
            if any(
                kw and (kw in _normalize_text(p["player_en"]) or kw in _normalize_text(p["player_ko"]))
                for kw in kws
            )
        ]

    if not all_players:
        return {
            "league": "Premier League",
            "season": "2026-2027",
            "team": official_team or "전체",
            "rankings": [],
            "note": f"요청하신 조건({official_team or player_name})에 해당하는 2026-2027 프리미어리그 선수 기록을 찾을 수 없습니다.",
        }

    sort_keys = {
        "assists": lambda p: (-p["assists"], -p["goals"], -p["rating"]),
        "attack_points": lambda p: (-p["attack_points"], -p["goals"], -p["assists"]),
        "rating": lambda p: (-p["rating"], -p["attack_points"]),
        "goals": lambda p: (-p["goals"], -p["assists"], -p["rating"]),
        "key_passes": lambda p: (-p["key_passes"], -p["assists"]),
        "passes": lambda p: (-p["passes"], -p["passes_accuracy"]),
        "tackles": lambda p: (-p["tackles"], -p["interceptions"]),
        "interceptions": lambda p: (-p["interceptions"], -p["tackles"]),
        "dribble_succ": lambda p: (-p["dribble_succ"], -p["rating"]),
        "shots_total": lambda p: (-p["shots_total"], -p["goals"]),
        "saves": lambda p: (-p["saves"], -p["rating"]),
        "yellow_cards": lambda p: (-p["yellow_cards"], -p["red_cards"]),
        "red_cards": lambda p: (-p["red_cards"], -p["yellow_cards"]),
        "cards_total": lambda p: (-p["cards_total"], -p["red_cards"], -p["yellow_cards"]),
        "pen_scored": lambda p: (-p["pen_scored"], -p["goals"]),
    }
    metric = sort_by if sort_by in sort_keys else "goals"
    all_players.sort(key=sort_keys[metric])

    label_map = {
        "goals": "득점 순위",
        "assists": "도움 순위",
        "attack_points": "공격포인트 순위",
        "rating": "평점 순위",
        "key_passes": "키패스 순위",
        "passes": "패스 순위",
        "tackles": "태클 순위",
        "interceptions": "인터셉트 순위",
        "dribble_succ": "드리블 성공 순위",
        "shots_total": "슈팅 순위",
        "saves": "골키퍼 선방 순위",
        "yellow_cards": "경고(옐로카드) 순위",
        "red_cards": "퇴장(레드카드) 순위",
        "cards_total": "카드(경고+퇴장) 순위",
        "pen_scored": "페널티킥 득점 순위",
    }

    ranked = []
    prev_val, prev_rank = None, 0
    for idx, p in enumerate(all_players[:15], start=1):
        val = p[metric]
        rank = prev_rank if val == prev_val else idx
        prev_val, prev_rank = val, rank
        entry = {
            "rank": rank,
            "player": p["player"],
            "team": p["team"],
            "goals": p["goals"],
            "assists": p["assists"],
            "attack_points": p["attack_points"],
            "rating": p["rating"] or None,
        }
        if metric not in entry:
            entry[metric] = val
        if metric in ("cards_total", "yellow_cards", "red_cards"):
            entry["yellow_cards"] = p["yellow_cards"]
            entry["red_cards"] = p["red_cards"]
        if metric == "passes":
            entry["passes_accuracy"] = p["passes_accuracy"]
        ranked.append(entry)

    return {
        "league": "Premier League",
        "season": "2026-2027",
        "team": official_team or "전체",
        "ranking_type": label_map[metric],
        "rankings": ranked,
    }

# 선수 개인 상세 통계 조회 (출전, 골, 도움, 평점, 슈팅 + 최신 top-scorers 동기화)
def fetch_player_personal_stats(player_name: str) -> Dict[str, Any]:
    if not player_name:
        return {}

    csv_row = find_player_in_csv(player_name)
    club_prof = get_player_profile(player_name)
    if csv_row:
        api_query = str(csv_row["player_en"])
        display_name = f"{csv_row['player_ko']} ({csv_row['player_en']})"
        canonical_club = f"{csv_row['team_ko']} ({csv_row['team']})"
    else:
        api_query = display_name = player_name.strip()
        canonical_club = ""

    players = _goal_get("/players", params={"search": api_query}, default=[])
    pl_ids = get_pl_team_ids()
    q_norm = _normalize_text(api_query)

    # 1순위: EPL 소속 + 이름 일치, 2순위: 이름 일치, 3순위: 첫 결과
    target = (
        next((p for p in players if p.get("teamId") in pl_ids and (q_norm in _normalize_text(p.get("name", "")) or _normalize_text(p.get("name", "")) in q_norm)), None)
        or next((p for p in players if q_norm in _normalize_text(p.get("name", "")) or _normalize_text(p.get("name", "")) in q_norm), None)
        or (players[0] if players else None)
    )
    if not target:
        return club_prof or {
            "player": display_name,
            "is_premier_league": False,
            "note": f"'{display_name}' 선수는 현재 2026-2027 프리미어리그(EPL) 소속이 아니거나 기록 데이터를 찾을 수 없습니다.",
        }

    is_epl = target.get("teamId") in pl_ids
    s_data = _goal_get(f"/players/{target.get('id')}/statistics", default={}) or {}
    basic = s_data.get("basic") or {}
    perf = s_data.get("performance") or {}
    attack = s_data.get("attacking") or {}

    goals = int(perf.get("goals") if perf.get("goals") is not None else (target.get("goals") or 0))
    assists = int(perf.get("assists") if perf.get("assists") is not None else (target.get("assists") or 0))

    # 최신 /top-scorers와 동기화하여 개인 스탯과 순위표 간 골/도움 불일치 방지
    if is_epl or club_prof:
        top_entry = get_pl_top_scorers_map().get(_player_merge_key(api_query))
        if top_entry:
            goals = max(goals, top_entry["goals"])
            assists = max(assists, top_entry["assists"])

    raw_team = target.get("team", {}).get("name") if isinstance(target.get("team"), dict) else target.get("team")
    api_team = basic.get("team") or raw_team or canonical_club or "미확인"

    if is_epl:
        note_msg = "2026-2027 프리미어리그 소속 구단 경기 기록입니다."
    elif club_prof or canonical_club:
        actual_club = club_prof.get("club") or canonical_club
        note_msg = f"선수의 실제 프리미어리그 소속 클럽은 {actual_club}이며, 현재 API 기록은 {api_team}(국가대표팀/타 대회) 기준 출전 기록입니다."
    else:
        note_msg = f"해당 선수는 현재 2026-2027 프리미어리그(EPL) 소속 선수가 아닙니다. (조회된 소속: {api_team})"

    return {
        "player": display_name,
        "team": api_team,
        "is_premier_league": is_epl,
        "injured": str(target.get("injured") or "No"),
        "note": note_msg,
        "club_profile": club_prof,
        "position": club_prof.get("position") or basic.get("position"),
        "number": club_prof.get("number") or basic.get("number"),
        "age": club_prof.get("age") or basic.get("age") or target.get("age"),
        "matches_played": perf.get("matchPlayed"),
        "goals": goals,
        "assists": assists,
        "attack_points": goals + assists,
        "rating": perf.get("rating") or target.get("rating"),
        "shots_total": attack.get("shotsTotal"),
        "key_passes": attack.get("keyPasses"),
        "passes": target.get("passes"),
        "tackles": target.get("tackles"),
        "saves": target.get("saves"),
        "dribble_succ": target.get("dribbleSucc"),
        "yellow_cards": perf.get("yellowCards"),
        "red_cards": perf.get("redCards"),
    }


def fetch_team_info(team_name: str = "", user_query: str = "") -> Dict[str, Any]:
    """구단 상세 정보 (감독, 홈구장, 수용인원, 연고지, 창단연도, 부상자 명단, 현재 순위)"""
    # 팀명 없이 리그 전체를 물은 경우 (부상자 현황 vs 20개 구단 감독·홈구장 전체)
    if not team_name:
        if any(k in user_query.lower() for k in ("부상", "결장", "injured", "injury")):
            all_p = get_pl_all_player_stats()
            injured_by_team: Dict[str, List[str]] = {}
            for p in all_p:
                if p.get("injured"):
                    injured_by_team.setdefault(p["team"], []).append(p["player"])
            return {
                "league": "Premier League",
                "season": "2026-2027",
                "total_injured": sum(len(v) for v in injured_by_team.values()),
                "injured_by_team": injured_by_team,
            }
        return {
            "league": "Premier League",
            "season": "2026-2027",
            "total_teams": len(get_pl_all_team_infos()),
            "teams": list(get_pl_all_team_infos()),
        }

    t_info = resolve_pl_team(team_name)
    if not t_info:
        return _non_epl_team_error(team_name)

    tid, api_name = t_info["team_id"], t_info["api_name"]
    td = _goal_get(f"/teams/{tid}", default={}) or {}
    coaches = [c.get("name") for c in td.get("coaches", []) if c.get("name")]

    # 해당 구단 현재 부상자 명단 조회
    team_players = _goal_get(f"/teams/{tid}/players", default=[]) or []
    injured_list = []
    for p in team_players:
        if str(p.get("injured") or "No").lower() == "yes":
            raw_name = p.get("name", "")
            m_row = find_player_in_csv(raw_name)
            injured_list.append({
                "player": f"{m_row['player_ko']} ({m_row['player_en']})" if m_row else raw_name,
                "position": m_row["position"] if m_row else p.get("type"),
                "number": f"{int(m_row['number'])}번" if (m_row and pd.notna(m_row["number"])) else p.get("number"),
            })

    standings = fetch_pl_standings().get("standings", [])
    st_row = next((st for st in standings if is_same_team(api_name, st.get("team", ""))), None)

    return {
        "team": td.get("name") or api_name,
        "season": "2026-2027",
        "coach": coaches if coaches else ["감독 정보 미등록"],
        "founded": td.get("founded"),
        "stadium": {
            "name": td.get("venueName"),
            "city": td.get("venueCity"),
            "address": td.get("venueAddress"),
            "capacity": td.get("venueCapacity"),
            "surface": td.get("venueSurface"),
        },
        "injured_count": len(injured_list),
        "injured_players": injured_list,
        "current_standings": st_row,
    }


def fetch_match_detail(
    team1: str = "",
    team2: str = "",
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> Dict[str, Any]:
    """최근 종료된 EPL 경기의 상세 리포트 (득점자·도움·시간 이벤트 + 점유율·슈팅·코너킥·패스 통계)"""
    pl_id = get_premier_league_id()
    if not pl_id:
        return {}

    t1_info = resolve_pl_team(team1) if team1 else None
    if team1 and not t1_info:
        return _non_epl_team_error(team1)
    t2_info = resolve_pl_team(team2) if team2 else None
    if team2 and not t2_info:
        return _non_epl_team_error(team2)

    t1_api = t1_info["api_name"] if t1_info else ""
    t2_api = t2_info["api_name"] if t2_info else ""

    matches = list(_get_pl_results_raw())
    if not matches:
        return {}
    matches.sort(key=lambda x: x.get("kickoffUtc", ""), reverse=True)

    target = None
    d_from = date_from or "2026-01-01"
    d_to = date_to or "2027-12-31"
    for m in matches:
        home, away = m.get("homeTeamName", ""), m.get("awayTeamName", "")
        if t1_api and not (is_same_team(t1_api, home) or is_same_team(t1_api, away)):
            continue
        if t2_api and not (is_same_team(t2_api, home) or is_same_team(t2_api, away)):
            continue
        if date_from or date_to:
            kst_dt = _utc_to_kst(m.get("kickoffUtc", ""))
            kst_date = kst_dt.strftime("%Y-%m-%d") if kst_dt else str(m.get("matchDate", ""))[:10]
            if not (d_from <= kst_date <= d_to):
                continue
        target = m
        break

    if not target:
        return {
            "note": f"요청하신 경기({t1_api or '전체'}{f' vs {t2_api}' if t2_api else ''})의 최근 종료 경기 상세 기록을 찾을 수 없습니다.",
        }

    mid = target.get("id")
    home, away = target.get("homeTeamName", ""), target.get("awayTeamName", "")
    kst_dt = _utc_to_kst(target.get("kickoffUtc", ""))

    # 1. 득점 / 도움 / 시간 이벤트
    raw_events = _goal_get(f"/fixtures/{mid}/events", default=[]) or []
    events = []
    for ev in raw_events:
        if ev.get("homeScorer"):
            events.append({
                "minute": f"{ev.get('time')}분",
                "team": home,
                "scorer": ev.get("homeScorer"),
                "assist": ev.get("homeAssist"),
                "score": ev.get("score"),
            })
        elif ev.get("awayScorer"):
            events.append({
                "minute": f"{ev.get('time')}분",
                "team": away,
                "scorer": ev.get("awayScorer"),
                "assist": ev.get("awayAssist"),
                "score": ev.get("score"),
            })

    # 2. 경기 주요 팀 스탯 (점유율, 슈팅, 유효슈팅, 코너킥, 파울, 경고, 패스)
    raw_stats = _goal_get(f"/fixtures/{mid}/statistics", default={}) or {}
    key_stat_types = {
        "Ball Possession", "Shots Total", "Shots On Goal", "On Target",
        "Corners", "Fouls", "Yellow Cards", "Red Cards", "Saves",
        "Passes Total", "Passes Accurate", "Offsides",
    }
    team_stats = {}
    full_time_stats = (raw_stats.get("match") or {}).get("fullTime") or [] if isinstance(raw_stats, dict) else []
    for s in full_time_stats:
        stype = s.get("type")
        if stype in key_stat_types:
            team_stats[stype] = {home: s.get("home"), away: s.get("away")}

    return {
        "match": f"{home} {target.get('homeTeamScore')} : {target.get('awayTeamScore')} {away}",
        "date_kst": kst_dt.strftime("%Y-%m-%d %H:%M KST") if kst_dt else target.get("matchDate"),
        "home_team": home,
        "away_team": away,
        "goals_events": events,
        "team_statistics": team_stats,
    }


def fetch_live_matches() -> Dict[str, Any]:
    """현재 실시간 진행 중인 프리미어리그(EPL) 라이브 경기 조회"""
    pl_id = get_premier_league_id()
    live_all = _goal_get("/fixtures/live", default=[]) or []
    epl_live = [
        {
            "match": f"{m.get('homeTeamName')} {m.get('homeTeamScore', 0)} : {m.get('awayTeamScore', 0)} {m.get('awayTeamName')}",
            "status": m.get("status") or m.get("matchStatus") or "LIVE",
            "minute": m.get("matchTime") or m.get("elapsed"),
        }
        for m in live_all
        if m.get("leagueId") == pl_id
    ]
    return {
        "league": "Premier League",
        "season": "2026-2027",
        "live_count": len(epl_live),
        "live_matches": epl_live,
        "note": "현재 실시간 진행 중인 프리미어리그 경기입니다." if epl_live else "현재 이 시각 실시간으로 진행 중인 프리미어리그 경기는 없습니다.",
    }


def fetch_pl_prediction_data(
    team1: str,
    team2: str = "",
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> Dict[str, Any]:
    """승부 예측 및 전력 분석용 데이터 패키지 (일정 + 양 팀 순위 + 최근 폼 + 시즌 맞대결)"""
    t1_info = resolve_pl_team(team1)
    if not t1_info:
        return _non_epl_team_error(team1)
    t1_api = t1_info["api_name"]

    t2_api = ""
    if team2 and not is_same_team(team1, team2):
        t2_info = resolve_pl_team(team2)
        if not t2_info:
            return _non_epl_team_error(team2)
        t2_api = t2_info["api_name"]

    target_match = None
    if t2_api:
        matches = fetch_pl_schedule(team_name=t1_api, date_from=date_from, date_to=date_to, team2=t2_api).get("season_matches", [])
        target_match = matches[0] if matches else None
    else:
        # 한 팀만 언급된 경우 다음 경기에서 상대팀 자동 추출
        matches = fetch_pl_schedule(team_name=t1_api, date_from=date_from, date_to=date_to).get("season_matches", [])
        if matches:
            target_match = matches[0]
            home, away = target_match.get("home_team", ""), target_match.get("away_team", "")
            t2_api = away if is_same_team(t1_api, home) else home

    standings = fetch_pl_standings().get("standings", [])
    t1_stat = next((st for st in standings if is_same_team(t1_api, st.get("team", ""))), None)
    t2_stat = next((st for st in standings if t2_api and is_same_team(t2_api, st.get("team", ""))), None)

    t1_results = fetch_pl_results(team_name=t1_api).get("recent_results", [])
    t2_results = fetch_pl_results(team_name=t2_api).get("recent_results", []) if t2_api else []
    h2h_past = fetch_pl_results(team_name=t1_api, team2=t2_api).get("recent_results", []) if t2_api else []

    return {
        "analysis_type": "PRE_MATCH_PREDICTION",
        "match_info": target_match or "현재 시즌 남은 예정 맞대결 일정 없음 (양 팀 전력 및 최근 흐름 기준 분석)",
        "season_h2h_results": h2h_past,
        "team1": {"name": t1_api, "standings": t1_stat, "recent_results": t1_results[:3]},
        "team2": {"name": t2_api, "standings": t2_stat, "recent_results": t2_results[:3]} if t2_api else None,
    }


# 의도 추출 및 메인 AI 검색 파이프라인
# OpenAI 기반 사용자 질문 의도, 팀명, 선수명 및 날짜 범위 추출
def extract_intent(user_query: str) -> Dict[str, Any]:
    today_dt = datetime.now(KST)
    today_str = today_dt.strftime("%Y-%m-%d")
    yesterday_str = (today_dt - timedelta(days=1)).strftime("%Y-%m-%d")

    prompt = f"""
    사용자의 축구 질문을 분석하세요.
    [기준 오늘 날짜]: {today_str} (어제: {yesterday_str}, 현재 축구 시즌: 2026-2027 시즌)

    [중요 - 2026-2027 시즌 프리미어리그(EPL) 공식 소속 20개 구단]:
    Arsenal(아스널/아스날), Aston Villa(애스턴 빌라), AFC Bournemouth(본머스), Brentford(브렌트퍼드),
    Brighton & Hove Albion(브라이턴), Chelsea(첼시), Coventry City(코번트리/코벤트리),
    Crystal Palace(크리스털 팰리스), Everton(에버턴), Fulham(풀럼), Hull City(헐 시티),
    Ipswich Town(입스위치), Leeds United(리즈), Liverpool(리버풀), Manchester City(맨시티),
    Manchester Utd(맨유), Newcastle United(뉴캐슬), Nottingham Forest(노팅엄),
    Sunderland(선덜랜드/선더랜드), Tottenham Hotspur(토트넘)
    * 주의: 입스위치(Ipswich Town), 코번트리(Coventry City), 헐 시티(Hull City), 선덜랜드(Sunderland), 리즈(Leeds United)는 모두 현재 2026-2027 EPL 정식 소속 구단입니다!
      절대 OUT_OF_SCOPE로 분류하거나 다른 팀(예: 헐 시티 -> Manchester City)으로 바꾸지 마세요.

    1. 팀명/선수명: 한글은 위 20개 구단의 공식 영문명으로 정확히 변환
       - 예: 아스날 -> Arsenal, 맨시티 -> Manchester City, 맨유 -> Manchester Utd, 토트넘 -> Tottenham Hotspur, 브렌트퍼드 -> Brentford, 입스위치 -> Ipswich Town, 코번트리 -> Coventry City, 헐 시티 -> Hull City, 선덜랜드 -> Sunderland, 리즈 -> Leeds United
       - 두 팀이 언급되었다면 primary_team과 secondary_team에 각각 넣으세요.
       - 두 명 이상의 선수를 비교하는 질문(예: '홀란드랑 사카 비교')이라면 player_name에 쉼표로 구분해 넣으세요 (예: "Erling Haaland, Bukayo Saka").
    2. 날짜/기간 추출 (KST 한국 시간 기준):
       - 특정 시기나 날짜 언급 시 date_from, date_to(YYYY-MM-DD) 추출:
         * 예: '어제' -> date_from: "{yesterday_str}", date_to: "{yesterday_str}"
         * 예: '내년 3월' -> date_from: "2027-03-01", date_to: "2027-03-31"
         * 주의: '이번 주', '주말' 일정은 영국 일요일 밤 경기(한국시간 월요일 새벽)까지 포함되도록 월요일 날짜까지 넉넉히 잡으세요.
       - 언급 없으면 null.
    3. 의도 분류 (intent):
       - HISTORICAL : 오직 프리미어리그(EPL)에 한정한 현재 시즌(2026-2027) 이전 과거 시즌 기록(예: 2023-24 EPL 우승팀, 작년 25-26 EPL, EPL 역대 최다 우승·득점왕 등) 질문 (단, 2026-2027 시즌 내 '어제/최근 경기 결과'는 RESULTS, 타 리그/월드컵/챔스 역사는 OUT_OF_SCOPE)
       - LIVE : 지금 이 순간 실시간으로 진행 중인 EPL 라이브 경기, 현재 스코어 질문
       - TEAM_INFO : EPL 구단의 현재 감독, 홈구장(경기장명·주소·연고지·수용인원), 창단 연도, 구단별/리그 부상자 명단 질문 (단, 특정 선수 1명의 부상 여부는 TOP_SCORERS로 분류해 player_name에 넣으세요)
       - MATCH_DETAIL : 최근 치러진 특정 EPL 경기의 득점자, 도움, 득점 시간, 볼 점유율, 슈팅 수, 코너킥, 파울, 패스 등 경기 상세 내용 질문
       - PLAYER_PROFILE : EPL 선수의 나이, 키, 생년, 등번호, 포지션, 소속 클럽, 구단별 선수 명단/포지션별 선수(예: 아스날 공격수, 토트넘 선수 명단), 또는 리그/팀별 최연소·최연장·최장신·최단신 스펙 질문
       - PREDICTION : 누가 이길지, 승부 예측, 전력 분석, 맞대결 전망, 예상 스코어, 이번 시즌 우승·강등·득점왕·도움왕 예측
       - SCHEDULED : 다음 경기 일정, 킥오프 시각, 언제 경기하는지, 특정 기간 일정, 이번 주 빅매치
       - STANDINGS : 현재 2026-2027 시즌 리그 순위표, 승점, 몇 위인지, 홈/원정 성적, 챔스/유로파/강등권, 팀 최다 득점/실점, 골득실
       - RESULTS : 현재 2026-2027 시즌 지난 경기 결과, 어제 경기, 최근 스코어, 전적
       - TOP_SCORERS : 현재 2026-2027 시즌 선수 득점·도움·공격포인트·평점·키패스·패스·태클·인터셉트·드리블·슈팅·선방(골키퍼)·경고/퇴장(카드)·PK 순위, 개인 스탯 및 특정 선수의 부상 여부
       - OUT_OF_SCOPE : 비축구 질문, 프리미어리그(EPL) 외 타 리그 질문(라리가·분데스리가·세리에A·MLS·사우디 등), 현재 EPL에 없는 선수들끼리의 비교(예: 호날두 vs 메시), 주관적·가상 질문, 잡담 등 EPL 데이터로 답할 수 없는 모든 질문
    4. 스펙 카테고리 (spec_category):
       - PLAYER_PROFILE 중 최연소 -> "youngest", 최연장 -> "oldest", 최장신 -> "tallest", 최단신 -> "shortest", 해당 없으면 null

    JSON 형식으로만 답하세요:
    {{"intent": "...", "primary_team": null, "secondary_team": null, "player_name": null, "spec_category": null, "date_from": null, "date_to": null}}
    """
    try:
        return json.loads(_call_llm(prompt, user_query, json_mode=True))
    except Exception:
        return {"intent": "OUT_OF_SCOPE"}


def _detect_ranking_metric(user_query: str) -> str:
    q = user_query.lower()
    if any(k in q for k in ("선방", "세이브", "save")):
        return "saves"
    if any(k in q for k in ("퇴장", "레드카드")) or re.search(r"\bred\b", q):
        return "red_cards"
    if any(k in q for k in ("경고", "옐로", "옐로우", "yellow")):
        return "yellow_cards"
    if any(k in q for k in ("카드", "card")):
        return "cards_total"
    if any(k in q for k in ("키패스", "키 패스", "결정적 패스", "key pass")):
        return "key_passes"
    if any(k in q for k in ("패스", "pass")):
        return "passes"
    if any(k in q for k in ("태클", "tackle")):
        return "tackles"
    if any(k in q for k in ("인터셉트", "가로채기", "intercept")):
        return "interceptions"
    if any(k in q for k in ("드리블", "dribble")):
        return "dribble_succ"
    if any(k in q for k in ("슈팅", "슛", "shot")):
        return "shots_total"
    if any(k in q for k in ("페널티", "패널티")) or re.search(r"\bpk\b", q):
        return "pen_scored"
    if any(k in q for k in ("도움", "어시", "assist")):
        return "assists"
    if any(k in q for k in ("공격포인트", "공포", "attack")):
        return "attack_points"
    if any(k in q for k in ("평점", "rating")):
        return "rating"
    return "goals"


# GOAL API + CSV 결합 AI 검색 메인 진입점
def process_ai_search(user_query: str) -> Dict[str, Any]:
    if client is None:
        from fastapi import HTTPException
        raise HTTPException(503, 'AI 검색을 사용하려면 OPENAI_API_KEY를 설정해주세요.')
    if not user_query or not user_query.strip():
        return {
            "intent": "EMPTY",
            "answer": "질문을 입력해 주세요! 프리미어리그(EPL) 경기 일정, 순위, 경기 결과, 득점·도움 순위, 승부 예측, 선수 정보에 대해 답변해 드립니다.",
            "sources": [],
        }

    intent_data = extract_intent(user_query)
    intent = (intent_data.get("intent") or "OUT_OF_SCOPE").strip().upper()
    team1 = (intent_data.get("primary_team") or intent_data.get("team_name") or "").strip()
    team2 = (intent_data.get("secondary_team") or "").strip()
    if _normalize_text(team1) in {"premier league", "epl", "프리미어리그"}:
        team1 = ""
    if _normalize_text(team2) in {"premier league", "epl", "프리미어리그"}:
        team2 = ""
    player_name = (intent_data.get("player_name") or "").strip()
    date_from = _sanitize_date(intent_data.get("date_from"))
    date_to = _sanitize_date(intent_data.get("date_to"))
    if date_from and date_to and date_from > date_to:
        date_from, date_to = date_to, date_from

    # 과거 시즌(2026-2027 이전) 날짜·연도가 감지되면 무조건 HISTORICAL로 고정 (할루시네이션 및 불필요한 API 호출 차단)
    if (date_from and date_from < "2026-07-01") or (date_to and date_to < "2026-07-01"):
        intent = "HISTORICAL"

    # 범위 밖 질문 즉시 차단
    if intent == "OUT_OF_SCOPE":
        return _epl_only_response(intent)

    # 과거 시즌 및 역대 기록 질문 차단 (할루시네이션 방지: 2026-2027 실시간 데이터만 제공)
    if intent == "HISTORICAL":
        return _epl_only_response(
            intent,
            "현재 서비스는 2026-2027 프리미어리그(EPL) 실시간 데이터만 제공하고 있어 이전 시즌 및 과거 기록은 지원하지 않습니다.",
        )

    real_data: Dict[str, Any] = {}
    sys_prompt = ""

    # 실시간 라이브 경기
    if intent == "LIVE":
        real_data = fetch_live_matches()
        sys_prompt = (
            "너는 EPL 전문 해설위원이야. 제공된 [실시간 라이브 경기 데이터]를 바탕으로 "
            "현재 진행 중인 프리미어리그 경기 여부와 스코어, 진행 시간을 정확하게 한국어로 안내해줘."
        )

    # 구단 상세 정보 (감독, 홈구장, 창단연도, 부상자 명단, 현재 순위)
    elif intent == "TEAM_INFO":
        real_data = fetch_team_info(team_name=team1, user_query=user_query)
        sys_prompt = (
            "너는 EPL 전문 해설위원이야. 제공된 [구단 상세 데이터(감독, 홈구장명·연고지·수용인원, 창단연도, 부상자 명단, 현재 순위)]를 바탕으로 "
            "사용자가 물어본 항목을 정확하고 친절하게 한국어로 답변해줘. 부상자 명단이 비어 있으면 현재 등록된 부상자가 없다고 안내해줘."
        )

    # 최근 경기 상세 리포트 (득점자·도움·시간·점유율·슈팅·코너킥·패스)
    elif intent == "MATCH_DETAIL":
        real_data = fetch_match_detail(team1=team1, team2=team2, date_from=date_from, date_to=date_to)
        sys_prompt = (
            "너는 EPL 전문 해설위원이야. 제공된 [경기 상세 리포트(득점자·도움·득점 시간 이벤트 및 점유율·슈팅·유효슈팅·코너킥·패스 통계)]를 바탕으로 "
            "경기 스코어, 득점자와 도움, 주요 팀 통계를 생생하고 정확하게 한국어로 정리해줘."
        )

    # 승부 예측 / 전력 분석 / 시즌 우승 예측
    elif intent == "PREDICTION":
        if team1:
            real_data = fetch_pl_prediction_data(team1, team2, date_from, date_to)
            sys_prompt = (
                "너는 최고의 EPL 축구 전술 분석가이자 해설위원이야. "
                "제공된 [실제 경기 일정(홈/원정), 양 팀의 리그 순위표(순위/승점/골득실), 최근 경기 결과(폼)] 팩트 데이터를 빠짐없이 모두 언급하여 분석해줘. "
                "양 팀 순위·승점·홈/원정·최근 경기 스코어를 상세히 제시한 뒤 객관적인 승부 예측(예상 스코어 포함)을 설득력 있게 한국어로 분석해줘."
            )
        elif any(k in user_query for k in ("득점왕", "골든부트", "도움왕", "어시스트왕", "공격포인트왕")):
            sort_by = _detect_ranking_metric(user_query)
            real_data = fetch_pl_scorers(player_name="", team_name="", sort_by=sort_by)
            sys_prompt = (
                "너는 최고의 EPL 축구 분석가이자 해설위원이야. "
                "제공된 [실제 2026-2027 프리미어리그 현재 선수 순위 데이터(순위, 골, 도움, 공격포인트, 평점)]를 바탕으로 "
                "현재 상위권 선수들의 수치와 격차를 객관적으로 비교하여 이번 시즌 득점왕/도움왕 유력 후보와 그 이유를 설득력 있게 한국어로 분석해줘."
            )
        elif any(k in user_query for k in ("우승", "강등", "챔스", "유로파", "4위", "상위권", "타이틀", "리그", "순위")):
            real_data = fetch_pl_standings()
            sys_prompt = (
                "너는 최고의 EPL 축구 전술 분석가이자 해설위원이야. "
                "제공된 [실제 프리미어리그 현재 순위표 데이터(순위, 승점, 경기 수, 골득실 등)]를 바탕으로 "
                "상위권 팀들의 순위와 승점 차, 공수 밸런스를 객관적으로 비교하여 이번 시즌 우승 후보와 이유를 설득력 있게 한국어로 분석해줘."
            )
        else:
            return _epl_only_response("OUT_OF_SCOPE")

    # 경기 일정 (두 팀 맞대결 일정 + 이번 주 빅매치 순위표 결합 지원)
    elif intent == "SCHEDULED":
        # '이번 주'/'주말' 질문 시 한국시간 월요일 새벽 경기(영국 일요일 밤) 누락 방지 (+1일 여유)
        effective_to = date_to
        if date_to and any(k in user_query for k in ("이번 주", "이번주", "주말", "빅매치")):
            try:
                effective_to = (datetime.strptime(date_to, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
            except ValueError:
                pass
        real_data = fetch_pl_schedule(team_name=team1, date_from=date_from, date_to=effective_to, team2=team2)
        if not real_data.get("error") and any(k in user_query for k in ("빅매치", "주요 경기", "볼만한", "빅 매치")):
            standings_list = fetch_pl_standings().get("standings", [])
            rank_map = {st.get("team", ""): int(st.get("rank") or 20) for st in standings_list}
            pts_map = {st.get("team", ""): st.get("points", "0") for st in standings_list}
            scored_fixtures = []
            for m in real_data.get("fixtures", []):
                h, a = m.get("home_team", ""), m.get("away_team", "")
                hr = next((r for t, r in rank_map.items() if is_same_team(h, t)), 20)
                ar = next((r for t, r in rank_map.items() if is_same_team(a, t)), 20)
                hp = next((p for t, p in pts_map.items() if is_same_team(h, t)), "0")
                ap = next((p for t, p in pts_map.items() if is_same_team(a, t)), "0")
                scored_fixtures.append({
                    **m,
                    "home_rank": hr, "home_points": hp,
                    "away_rank": ar, "away_points": ap,
                    "rank_sum": hr + ar,
                })
            # 양 팀 모두 상위권인 경기(순위 합이 낮은 순) TOP 5를 빅매치 후보로 선별
            scored_fixtures.sort(key=lambda x: (x["rank_sum"], x.get("date", "")))
            real_data["recommended_big_matches"] = scored_fixtures[:5]
            sys_prompt = (
                "너는 EPL 전문 해설위원이야. 제공된 recommended_big_matches(양 팀의 현재 순위 합이 가장 높은 상위권 빅매치 TOP 5)를 중심으로 "
                "가장 주목할 만한 이번 주 빅매치 TOP 3~5를 선정해, 각 경기의 한국시간(KST) 킥오프 시각과 양 팀의 실제 현재 순위·승점, 관전 포인트를 깔끔하게 한국어로 추천해줘. "
                "하위권 팀과의 일방적인 경기는 빅매치로 꼽지 마."
            )
        else:
            sys_prompt = (
                "너는 EPL 전문 해설위원이야. 제공된 실제 [GOAL API 경기 데이터]만 참고해서 정확하고 자연스럽게 한국어로 답변해줘. "
                "조회된 경기가 0건이면 해당 기간에 예정된 경기가 없다고 정확히 안내해줘."
            )

    # 순위표 (전체 + 홈/원정 성적 포함, '최근 결과와 순위' 복합 질문도 동시 제공)
    elif intent == "STANDINGS":
        if team1 and not resolve_pl_team(team1):
            return _epl_only_response(intent, _non_epl_team_error(team1)["message"])
        real_data = fetch_pl_standings()
        wants_results = any(k in user_query.lower() for k in ("최근", "결과", "스코어", "경기력", "전적", "result"))
        if wants_results:
            res_data = fetch_pl_results(team_name=team1, date_from=date_from, date_to=date_to, team2=team2)
            if not res_data.get("error"):
                real_data["recent_results"] = res_data.get("recent_results", [])
            sys_prompt = (
                "너는 EPL 전문 해설위원이야. 제공된 [GOAL API 순위표 데이터(순위·승점·승무패·득실차·홈/원정 성적)]와 "
                "[최근 경기 결과 데이터(recent_results)]를 모두 빠짐없이 반영하여, "
                "최근 경기 결과와 현재 리그 순위·승점을 함께 깔끔하게 한국어로 정리해줘."
            )
        else:
            sys_prompt = (
                "너는 EPL 전문 해설위원이야. 제공된 실제 [GOAL API 순위표 데이터]의 전체 순위, 승점, 득실점뿐만 아니라 "
                "홈 성적(home_record)과 원정 성적(away_record)도 포함되어 있어. 질문에 맞게 정확한 수치를 비교하여 한국어로 답변해줘."
            )

    # 지난 경기 결과 (KST 날짜 및 맞대결 필터 지원, '최근 결과와 순위' 복합 질문 시 순위표 함께 제공)
    elif intent == "RESULTS":
        real_data = fetch_pl_results(team_name=team1, date_from=date_from, date_to=date_to, team2=team2)
        wants_standings = any(k in user_query.lower() for k in ("순위", "승점", "몇 위", "몇위", "랭킹", "standing", "rank"))
        if wants_standings and not real_data.get("error"):
            st_rows = fetch_pl_standings().get("standings", [])
            if team1:
                t1_info = resolve_pl_team(team1)
                t1_api = t1_info["api_name"] if t1_info else team1
                matched_st = [st for st in st_rows if is_same_team(t1_api, st.get("team", ""))]
                real_data["team_standings"] = matched_st[0] if matched_st else None
                real_data["league_standings_top5"] = st_rows[:5]
            else:
                real_data["standings"] = st_rows
            sys_prompt = (
                "너는 EPL 전문 해설위원이야. 제공된 [GOAL API 경기 결과 데이터]와 [현재 리그 순위 데이터(team_standings/standings)]를 "
                "모두 빠짐없이 반영해 최근 경기 결과(KST 날짜·스코어)와 현재 순위·승점·승무패·득실차를 함께 정확하게 한국어로 정리해줘. "
                "날짜와 수치를 절대 왜곡하지 마."
            )
        else:
            sys_prompt = (
                "너는 EPL 전문 해설위원이야. 제공된 실제 [GOAL API 경기 결과 데이터]를 바탕으로 한국시간(KST) 날짜와 스코어를 정확하게 한국어로 안내해줘. "
                "만약 matches_in_requested_period가 비어 있다면 요청한 날짜에는 치러진 경기가 없음을 먼저 명확히 밝히고 "
                "latest_results_reference를 '가장 최근 경기 참고 정보'로 구분해서 안내해줘. 날짜를 절대 왜곡하지 마."
            )

    # 득점/도움/공격포인트/평점 순위 및 선수 개인 스탯
    elif intent == "TOP_SCORERS":
        player_list = _split_player_names(player_name)
        if len(player_list) >= 2:
            stats_list = [fetch_player_personal_stats(p) for p in player_list]
            if not any(s.get("is_premier_league") or s.get("club_profile") for s in stats_list):
                return _epl_only_response("OUT_OF_SCOPE")
            real_data = {"comparison_players": stats_list}
            sys_prompt = (
                "너는 EPL 전문 해설위원이야. 제공된 여러 선수의 [선수 상세 스탯 데이터]를 바탕으로 "
                "각 선수의 프리미어리그 소속 여부, 소속 클럽, 출전 경기 수, 골, 도움, 공격포인트, 평점 등을 객관적으로 비교 분석해줘. "
                "프리미어리그 소속이 아니거나 기록이 없는 선수는 그 사실을 명확히 밝히고 없는 기록을 지어내지 마."
            )
        elif player_name:
            p_stats = fetch_player_personal_stats(player_name)
            if p_stats and not p_stats.get("is_premier_league") and not p_stats.get("club_profile"):
                return _epl_only_response("OUT_OF_SCOPE", f"'{player_name}' 선수는 현재 2026-2027 프리미어리그(EPL) 소속 선수가 아닙니다.")
            real_data = p_stats or fetch_pl_scorers(player_name=player_name, team_name=team1)
            sys_prompt = (
                "너는 EPL 전문 해설위원이야. 제공된 선수의 실제 스탯 데이터를 바탕으로 소속 클럽, 출전 경기 수, 골, 도움, 공격포인트, 평점 등을 정확하게 한국어로 알려줘. "
                "만약 is_premier_league가 False이거나 note에 국가대표팀/타 대회 기록임이 명시되어 있다면 답변 서두에 반드시 명확히 밝혀줘."
            )
        else:
            q_low = user_query.lower()
            wants_goals = any(k in q_low for k in ("득점", "골", "goal", "scorer"))
            wants_assists = any(k in q_low for k in ("도움", "어시", "assist"))
            if wants_goals and wants_assists:
                goals_data = fetch_pl_scorers(player_name="", team_name=team1, sort_by="goals")
                if goals_data.get("error") == "NON_EPL_TEAM":
                    real_data = goals_data
                else:
                    assists_data = fetch_pl_scorers(player_name="", team_name=team1, sort_by="assists")
                    real_data = {
                        "league": "Premier League",
                        "season": "2026-2027",
                        "team": goals_data.get("team", "전체"),
                        "goals_ranking": goals_data.get("rankings", [])[:10],
                        "assists_ranking": assists_data.get("rankings", [])[:10],
                    }
                sys_prompt = (
                    "너는 EPL 전문 해설위원이야. 제공된 [GOAL API 데이터]의 goals_ranking(득점 순위)과 "
                    "assists_ranking(도움 순위) 두 가지 순위표를 모두 빠짐없이 구분하여, rank(공동 순위 포함)와 수치를 "
                    "정확히 그대로 따라 한국어로 깔끔하게 정리해줘."
                )
            else:
                sort_by = _detect_ranking_metric(user_query)
                real_data = fetch_pl_scorers(player_name="", team_name=team1, sort_by=sort_by)
                sys_prompt = (
                    "너는 EPL 전문 해설위원이야. 제공된 [GOAL API 데이터]의 ranking_type과 rank(공동 순위 포함)를 "
                    "정확히 그대로 따라 한국어로 답변해줘. 순위와 수치(골/도움/공격포인트/평점)를 임의로 바꾸거나 순서를 섞지 마."
                )

    # 선수 프로필 및 신체 스펙 (팀별 스펙 필터링 + 다중 선수 지원)
    elif intent == "PLAYER_PROFILE":
        spec_cat = intent_data.get("spec_category")
        player_list = _split_player_names(player_name)
        if spec_cat in ("youngest", "oldest", "tallest", "shortest"):
            real_data = get_player_spec_ranking(spec_cat, top_n=3, team_name=team1)
            sys_prompt = (
                "너는 EPL 전문 해설위원이야. 제공된 프리미어리그(또는 특정 구단) 선수 스펙 순위 데이터를 바탕으로 "
                "순위와 선수명, 소속팀, 나이/키 등을 자연스럽고 정확하게 한국어로 답변해줘."
            )
        elif len(player_list) >= 2:
            prof_list = [get_player_profile(p) or fetch_player_personal_stats(p) for p in player_list]
            if not any(p.get("club") or p.get("is_premier_league") or p.get("club_profile") for p in prof_list):
                return _epl_only_response("OUT_OF_SCOPE")
            real_data = {"comparison_profiles": prof_list}
            sys_prompt = "너는 EPL 전문 해설위원이야. 제공된 선수들의 실제 소속팀, 나이, 키, 포지션 등 프로필 데이터를 비교하여 친절하고 정확하게 한국어로 안내해줘."
        elif player_name:
            prof = get_player_profile(player_name)
            if prof:
                real_data = prof
                sys_prompt = "너는 EPL 전문 해설위원이야. 제공된 선수의 실제 소속팀, 나이, 생년, 키, 등번호, 포지션 등 프로필 데이터를 바탕으로 친절하고 정확하게 한국어로 안내해줘."
            else:
                p_stats = fetch_player_personal_stats(player_name)
                if not p_stats.get("is_premier_league") and not p_stats.get("club_profile"):
                    return _epl_only_response("OUT_OF_SCOPE", f"'{player_name}' 선수는 현재 2026-2027 프리미어리그(EPL) 소속 선수가 아닙니다.")
                real_data = p_stats
                sys_prompt = "너는 EPL 전문 해설위원이야. 제공된 선수의 실제 정보를 왜곡 없이 정확하게 한국어로 설명해줘."
        elif team1:
            pos_filter = _detect_position_filter(user_query)
            real_data = get_team_roster(team1, position=pos_filter)
            sys_prompt = (
                "너는 EPL 전문 해설위원이야. 제공된 구단의 실제 [선수 명단 데이터]를 바탕으로 "
                "선수의 한글 이름, 포지션, 등번호, 나이, 키 등을 깔끔하게 정리해서 한국어로 안내해줘."
            )
        else:
            return _epl_only_response("OUT_OF_SCOPE")

    else:
        return _epl_only_response("OUT_OF_SCOPE")

    # 공통 비-EPL 구단 에러 일괄 처리
    if real_data.get("error") == "NON_EPL_TEAM":
        return _epl_only_response("OUT_OF_SCOPE", real_data.get("message", ""))

    if not real_data or not any(real_data.values()):
        return {
            "intent": intent,
            "answer": f"요청하신 {team1 or player_name or '프리미어리그'} 관련 최신 데이터를 찾을 수 없습니다.",
            "sources": [],
        }

    user_prompt = (
        f"[현재 기준]: 2026-2027 프리미어리그 시즌 (2026년)\n"
        f"질문: {user_query}\n\n[데이터]:\n{json.dumps(real_data, ensure_ascii=False)}"
    )
    return {
        "intent": intent,
        "answer": _call_llm(sys_prompt + SEASON_GUIDE, user_prompt),
        "sources": [real_data],
    }


if __name__ == "__main__":
    sample_query = "이번 주 빅매치 추천해줘"
    res = process_ai_search(sample_query)
    print(f"[질문]: {sample_query}\n[의도]: {res.get('intent')}\n[답변]:\n{res['answer']}")
