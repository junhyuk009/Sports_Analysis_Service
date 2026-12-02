# 리그 팀&순위 페이지 <<>> 팀 상세 정보 페이지
#  - 일정 / 순위 전환 : FastAPI 호출 (Goal API + DB 를 백엔드가 처리)
#  - 팀 선택 목록     : DB 직접 조회 (myteam.py 와 같은 방식, get_teams.sql)
# ※ 백엔드 서버가 켜져 있어야 함:  python -m uvicorn src.backend.main:app --reload
import os
from datetime import date, timedelta
import psycopg
import requests
import streamlit as st
from pathlib import Path
from common.header import show_header
from src.backend.database.db import DATABASE_URL, SQL_DIR
from common.style import hide_sidebar


show_header() # 상단 바
hide_sidebar() # 사이드바 숨김

st.title("League & Rank")

# FastAPI 주소
API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000")


# ----------------------------------------------------------------------
# DB 함수 (myteam.py 와 동일한 방식)
# ----------------------------------------------------------------------
@st.cache_data(ttl=3600)
def get_teams():
    """전체 팀 목록 조회 → [(team_id, team_name_en, team_name_ko, image), ...]"""
    sql = (Path(SQL_DIR) / "get_teams.sql").read_text(encoding="utf-8")

    with psycopg.connect(DATABASE_URL or os.getenv("DATABASE_URL")) as conn:
        return conn.execute(sql).fetchall()


# ----------------------------------------------------------------------
# API 함수 (FastAPI 호출)
# ----------------------------------------------------------------------
@st.cache_data(ttl=60)
def call_api(path, params):
    """FastAPI 호출 → (데이터, 오류메시지)"""
    try:
        response = requests.get(f"{API_BASE_URL}{path}", params=params, timeout=30)
    except requests.RequestException:
        return None, "백엔드 서버에 연결할 수 없습니다. uvicorn 이 실행 중인지 확인해주세요."

    if response.status_code >= 400:
        try:
            detail = response.json().get("detail")
        except ValueError:
            detail = response.text[:200]
        return None, f"데이터를 불러오지 못했습니다. ({response.status_code}) {detail}"

    return response.json(), None


# ----------------------------------------------------------------------
# 상단 컨트롤: 일정/순위 전환 + 팀 선택
# ----------------------------------------------------------------------
my_team_id = st.session_state.get("my_team_external_id")

teams = get_teams()
team_names = {team[0]: (team[2] or team[1]) for team in teams}  # {team_id: 표시 이름}
team_options = [None] + list(team_names.keys())

col1, col2, col3 = st.columns([2, 3, 1])

with col1:
    view = st.segmented_control(
        "보기",
        options=["일정", "순위"],
        default="일정",
        key="league_view",
        label_visibility="collapsed",
    ) or "일정"

with col2:
    # 기본 선택: 로그인 사용자의 MY TEAM
    selected_team_id = st.selectbox(
        "팀 선택",
        options=team_options,
        index=team_options.index(my_team_id) if my_team_id in team_options else 0,
        format_func=lambda team_id: "전체 팀" if team_id is None else team_names[team_id],
        key="league_team",
        label_visibility="collapsed"
    )

with col3:
    if st.button("새로고침", use_container_width=True):
        call_api.clear()
        st.session_state.league_refresh = True


refresh = st.session_state.pop("league_refresh", False)


# ----------------------------------------------------------------------
# 일정 화면
# ----------------------------------------------------------------------
def show_fixtures():
    today = date.today()
    period = st.date_input(
        "기간",
        value=(today - timedelta(days=7), today + timedelta(days=7)),
        key="league_period",
    )

    # 날짜 두 개를 다 고르기 전에는 대기
    if not isinstance(period, tuple) or len(period) != 2:
        st.info("시작일과 종료일을 선택해주세요.")
        return

    params = {
        "date_from": period[0].isoformat(),
        "date_to": period[1].isoformat(),
        "refresh": refresh,
    }
    if selected_team_id:
        params["team_id"] = selected_team_id

    data, error = call_api("/api/v1/fixtures", params)

    if error:
        st.error(error)
        return

    if data["is_stale"]:
        st.warning("Goal API 호출에 실패해서 이전에 저장된 일정을 보여주고 있습니다.")

    if data["count"] == 0:
        st.info("해당 기간에 경기가 없습니다.")
        return

    for day in data["days"]:
        st.subheader(day["date"])

        for match in day["matches"]:
            home = match["home_team"]
            away = match["away_team"]

            if match["home_score"] is not None:
                score = f"{match['home_score']} : {match['away_score']}"
            else:
                score = "vs"

            with st.container(border=True):
                c_time, c_home_logo, c_home, c_score, c_away, c_away_logo, c_status = st.columns(
                    [1, 0.5, 2, 1.2, 2, 0.5, 1]
                )

                c_time.write(match["time"])
                if home["image"]:
                    c_home_logo.image(home["image"], width=28)
                c_home.markdown(f"**{home['name'] or '-'}**")
                c_score.markdown(f"### {score}")
                c_away.markdown(f"**{away['name'] or '-'}**")
                if away["image"]:
                    c_away_logo.image(away["image"], width=28)
                c_status.write(match["status_label"])


# ----------------------------------------------------------------------
# 순위 화면
# ----------------------------------------------------------------------
def show_standings():
    params = {"refresh": refresh}
    if selected_team_id:
        params["my_team_id"] = selected_team_id  # 선택한 팀 강조

    data, error = call_api("/api/v1/standings", params)

    if error:
        st.error(error)
        return

    for row in data['rows']:
        team = row['team']

        is_selected = row['is_my_team']
        # 선택한 팀 줄 강조
        if is_selected:
            st.markdown("""
                    <style>
                    .st-key-selected-team-card {
                        background-color: rgba(255, 200, 0, 0.25);
                        border: 2px solid #FFC800;
                        border-radius: 10px;
                    }
                    </style>
                """, unsafe_allow_html=True)

        with st.container(
                border=True,
                key="selected-team-card" if is_selected else f"team-{team['team_id']}"):
            col1, col2, col3, col4, col5 = st.columns(
                [1, 1, 5, 1.5, 1]
            )
            with col1:
                st.write(f'## &nbsp;{row['position']}')

            with col2:
                if team['image']:
                    st.image(team['image'], width=40)

            with col3:
                st.markdown(f'**{team["name"]}**')
                st.caption(
                    f'{row['played']}&nbsp;경기&nbsp;|&nbsp;'
                    f'{row['won']}&nbsp;승&nbsp;'
                    f'{row['draw']}&nbsp;무&nbsp;'
                    f'{row['lost']}&nbsp;패&nbsp;|&nbsp;'
                    f'{row['goals_for']}&nbsp;득점&nbsp;'
                    f'{row['goals_against']}&nbsp;실점&nbsp;'
                    f'{row['goal_difference']}&nbsp;득실&nbsp;'
                )

            with col4:
                st.metric('승점', row['points'])

            with col5:
                if st.button('상세보기', key=f"detail_{team['team_id']}"):
                    st.session_state.selected_team_id = team['team_id']
                    st.switch_page('pages/team.py')


    st.caption(f"업데이트: {data['updated_at'][:16].replace('T', ' ')}")


# ----------------------------------------------------------------------
st.set_page_config(
    page_title="League & Rank",
    layout="wide",
    initial_sidebar_state="collapsed"
)
if view == "일정":
    show_fixtures()
else:
    show_standings()
