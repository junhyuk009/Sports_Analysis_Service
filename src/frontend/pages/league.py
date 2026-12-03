# 리그 팀&순위 페이지 <<>> 팀 상세 정보 페이지
#  - 일정 / 순위 전환 : FastAPI 호출 (Goal API + DB 를 백엔드가 처리)
#  - 팀 선택 목록     : DB 직접 조회 (myteam.py 와 같은 방식, get_teams.sql)
import os
from datetime import date, timedelta
import pandas as pd
import psycopg
import streamlit as st
from pathlib import Path
from common.header import show_header
from common.api import get_fixtures, get_standings, get_top_players, clear_api_cache, show_match_card
from src.backend.database.db import DATABASE_URL, SQL_DIR
from common.style import hide_sidebar

show_header() # 상단 바
hide_sidebar() # 사이드바 숨김

st.title("League & Rank")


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
# 상단: 일정/순위 전환 + 팀 선택 + 새로고침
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
        default="순위",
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
        label_visibility="collapsed",
    )

with col3:
    refresh = st.button("새로고침", use_container_width=True)
    if refresh:
        clear_api_cache()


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

    data, error = get_fixtures(period[0], period[1], selected_team_id, refresh)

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
            show_match_card(match)


# ----------------------------------------------------------------------
# 순위 화면
# ----------------------------------------------------------------------
def show_standings():
    data, error = get_standings(selected_team_id, refresh)  # 선택한 팀 줄 강조

    if error:
        st.error(error)
        return

    df = pd.DataFrame([
        {
            "순위": row["position"],
            "로고": row["team"]["image"],
            "팀": row["team"]["name"],
            "경기": row["played"],
            "승": row["won"],
            "무": row["draw"],
            "패": row["lost"],
            "득점": row["goals_for"],
            "실점": row["goals_against"],
            "득실": row["goal_difference"],
            "승점": row["points"],
            "_my": row["is_my_team"],
        }
        for row in data["rows"]
    ])

    # 선택한 팀 줄 강조
    def highlight(row):
        color = "background-color: rgba(255, 200, 0, 0.25)" if row["_my"] else ""
        return [color] * len(row)

    st.dataframe(
        df.style.apply(highlight, axis=1),
        hide_index=True,
        use_container_width=True,
        height=35 * (len(df) + 1) + 3,
        column_order=["순위", "로고", "팀", "경기", "승", "무", "패", "득점", "실점", "득실", "승점"],
        column_config={"로고": st.column_config.ImageColumn("", width="small")},
    )
    st.caption(f"업데이트: {data['updated_at'][:16].replace('T', ' ')}")

    show_top_players()  # [추가] 득점 / 도움 TOP 5


# ----------------------------------------------------------------------
# [추가] 득점 / 도움 TOP 5
# ----------------------------------------------------------------------
def show_player_rows(players, key, unit):
    """선수 한 줄: 순위 | 사진 | 이름 (팀) | 기록"""
    if not players:
        st.caption("기록이 없습니다.")
        return

    for player in players:
        is_selected = selected_team_id and player["team"]["team_id"] == selected_team_id

        with st.container(border=True):
            rank_col, photo_col, name_col, stat_col = st.columns([0.6, 0.9, 4, 1.4])

            rank_col.markdown(f"**{player['rank']}**")
            if player["image"]:
                photo_col.image(player["image"], width=40)
            elif player["team"]["image"]:
                photo_col.image(player["team"]["image"], width=32)

            name = f"**{player['name']}**" + (" ⭐" if is_selected else "")
            name_col.markdown(f"{name}  \n{player['team']['name'] or '-'}")
            stat_col.markdown(f"#### {player[key]}{unit}")


def show_top_players():
    st.subheader("득점 · 도움 TOP 5")

    data, error = get_top_players(5, refresh)

    if error:
        st.warning(error)
        return

    goal_col, assist_col = st.columns(2)

    with goal_col:
        st.markdown("**⚽ 득점**")
        show_player_rows(data["goals"], "goals", "골")

    with assist_col:
        st.markdown("**🅰️ 도움**")
        show_player_rows(data["assists"], "assists", "개")

    st.caption(f"{data['note']} · 선택한 팀 선수는 ⭐ 표시")


# ----------------------------------------------------------------------
if view == "일정":
    show_fixtures()
else:
    show_standings()
