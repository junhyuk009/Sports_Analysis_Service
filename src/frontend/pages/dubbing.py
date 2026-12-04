import streamlit as st
from src.backend.logic.dubbing_logic import (
    get_current_pl_teams,
    show_highlight_dubbing
)
from common.header import show_header
from common.style import hide_sidebar

show_header(show_monitor=False)
hide_sidebar()

st.title("하이라이트 더빙")

# EPL 팀 목록 조회
teams = get_current_pl_teams()

if not teams:
    st.warning("팀 목록을 불러올 수 없습니다.")
    st.stop()

# 팀 선택
selected_team = st.selectbox(
    "하이라이트를 검색할 팀 선택",
    options=teams,
    format_func=lambda team: team.get("name", "이름 없음"),
    index=None,
    placeholder="EPL 팀을 선택하세요."
)

# 선택한 팀의 하이라이트 더빙 화면
if selected_team:
    team_id = selected_team["id"]
    team_name = selected_team["name"]

    show_highlight_dubbing(
        team_name=team_name,
        team_id=team_id
    )