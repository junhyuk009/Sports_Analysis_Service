# FastAPI 호출 공통 함수 + 경기 카드
# league.py, myteam.py 에서 같이 사용
# ※ 백엔드 서버가 켜져 있어야 함 (project2 폴더에서):
#    python -m uvicorn src.backend.main:app --reload
import os

import requests
import streamlit as st

# FastAPI 주소
API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000")


@st.cache_data(ttl=60, show_spinner="불러오는 중...")
def call_api(path, params=None):
    """
    FastAPI GET 호출 → (데이터, 오류메시지)
    같은 요청은 60초 동안 다시 호출하지 않음 (화면 이동/새로고침 시 속도 향상)
    """
    try:
        response = requests.get(f"{API_BASE_URL}{path}", params=params, timeout=60)
    except requests.RequestException:
        return None, "백엔드 서버에 연결할 수 없습니다. uvicorn 이 실행 중인지 확인해주세요."

    if response.status_code >= 400:
        try:
            detail = response.json().get("detail")
        except ValueError:
            detail = response.text[:200]

        if isinstance(detail, dict):
            detail = detail.get("message") or detail
        return None, f"데이터를 불러오지 못했습니다. ({response.status_code}) {detail}"

    return response.json(), None


def clear_api_cache():
    """새로고침 버튼용 - 저장된 응답 지우기"""
    call_api.clear()


def get_fixtures(date_from, date_to, team_id=None, refresh=False):
    """리그 일정 (/api/v1/fixtures)"""
    params = {
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "refresh": refresh,
    }
    if team_id:
        params["team_id"] = team_id
    return call_api("/api/v1/fixtures", params)


def get_standings(my_team_id=None, refresh=False):
    """리그 순위 (/api/v1/standings)"""
    params = {"refresh": refresh}
    if my_team_id:
        params["my_team_id"] = my_team_id
    return call_api("/api/v1/standings", params)


def get_top_players(limit=5, refresh=False):
    """[추가] 득점 / 도움 TOP N (/api/v1/top_players)"""
    return call_api("/api/v1/top_players", {"limit": limit, "refresh": refresh})


def get_player(player_id):
    """[추가] 선수 상세 (/api/v1/players/{player_id})"""
    return call_api(f"/api/v1/players/{player_id}")


def get_player_stats(player_id):
    """[추가] 선수 시즌 통계 (/api/v1/players/{player_id}/stats)"""
    return call_api(f"/api/v1/players/{player_id}/stats")


def get_player_recent(player_id, limit=5):
    """[추가] 선수 최근 출전 기록 (/api/v1/players/{player_id}/recent)"""
    return call_api(f"/api/v1/players/{player_id}/recent", {"limit": limit})


def get_team_players(team_id):
    """[추가] 팀 선수단 (/api/v1/players/team/{team_id})"""
    return call_api(f"/api/v1/players/team/{team_id}")


def all_matches(fixtures):
    """일정 응답(날짜별 묶음) → 경기 리스트 (시간순)"""
    return [match for day in fixtures["days"] for match in day["matches"]]


def show_match_card(match, show_date=False, highlight_team_id=None, card_key=None):
    """
    경기 1개 카드
    [시간] [홈 로고] 홈팀  2 : 1 원정팀 [원정 로고] [상태] [상세기록]
    highlight_team_id: 이 팀 이름을 굵게 + 승/무/패 표시
    """
    home = match["home_team"]
    away = match["away_team"]

    if match["home_score"] is not None:
        score = f"{match['home_score']} : {match['away_score']}"
    else:
        score = "vs"

    def team_name(team):
        name = team["name"] or "-"
        return f"{name}" if team["team_id"] == highlight_team_id or not highlight_team_id else name

    # 내 팀 기준 승/무/패
    badge = match["status_label"]
    if highlight_team_id and match["result"]:
        is_home = home["team_id"] == highlight_team_id
        if match["result"] == "DRAW":
            badge = "⚪ 무"
        elif (match["result"] == "HOME_WIN") == is_home:
            badge = "🟢 승"
        else:
            badge = "🔴 패"

    when = f"{match['date'][5:]} {match['time']}" if show_date else match["time"]

    with st.container(border=True, key=card_key):
        c_time, c_home_logo, c_home, c_score, c_away, c_away_logo, c_status, c_detail = st.columns(
            [1.3, 0.5, 2, 1.2, 2, 0.5, 1, 1.2]
        )

        c_time.write(when)

        if home["image"]:
            c_home_logo.image(home["image"], width=28)

        c_home.markdown(team_name(home))
        c_score.markdown(f"#### {score}")
        c_away.markdown(team_name(away))

        if away["image"]:
            c_away_logo.image(away["image"], width=28)

        c_status.write(badge)

        if match.get("status") == "FINISHED":
            if c_detail.button(
                "상세기록",
                key=f"matchdetail{match['match_id']}"
            ):
                st.session_state["selected_match"] = match
                st.session_state["selected_match_id"] = match["match_id"]
                st.switch_page("pages/match_info.py")


# ----------------------------------------------------------------------
# [추가] 실시간 중계 (백엔드 메모리 캐시를 읽기만 함 → 자주 불러도 Goal API 호출 없음)s
# ----------------------------------------------------------------------
@st.cache_data(ttl=15, show_spinner=False)
def _call_live(path):
    """실시간용: 15초만 저장 (화면이 15초마다 새로고침되므로 항상 최신)"""
    return _plain_get(path)


def _plain_get(path):
    try:
        response = requests.get(f"{API_BASE_URL}{path}", timeout=10)
    except requests.RequestException:
        return None, "백엔드 서버에 연결할 수 없습니다. uvicorn 이 실행 중인지 확인해주세요."
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail")
        except ValueError:
            detail = response.text[:200]
        return None, f"({response.status_code}) {detail}"
    return response.json(), None


def get_live_matches():
    """진행 중인 경기 목록 (/api/v1/live/matches)"""
    return _call_live("/api/v1/live/matches")


def get_live_match(match_id):
    """경기 1개 이벤트 로그 + 텍스트 중계 (/api/v1/live/matches/{id})"""
    return _call_live(f"/api/v1/live/matches/{match_id}")
