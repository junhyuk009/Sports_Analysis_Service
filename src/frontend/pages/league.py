# 리그 팀&순위 페이지 <<>> 팀 상세 정보 페이지
#  - 일정 / 순위 전환 : FastAPI 호출 (Goal API + DB 를 백엔드가 처리)
#  - 팀 선택 목록     : DB 직접 조회 (myteam.py 와 같은 방식, get_teams.sql)
import os
import html
from datetime import date, timedelta
import psycopg
import streamlit as st
from pathlib import Path
from common.header import show_header
from common.api import get_fixtures, get_top_players, clear_api_cache, show_match_card, call_api
from src.backend.database.db import DATABASE_URL, SQL_DIR
from common.style import hide_sidebar
from src.backend.logic.comments import show_comments

st.set_page_config(
    page_title="축구 승부 예측 서비스",
    page_icon="⚽",
    layout="wide"
)

show_header(show_monitor=False) # 상단 바
hide_sidebar() # 사이드바 숨김


# ----------------------------------------------------------------------
# [수정] 페이지 스타일 → src/frontend/styles/league.css 파일로 분리
# ----------------------------------------------------------------------
CSS_PATH = Path(__file__).resolve().parents[1] / "styles" / "league.css"


def load_page_css(css_path):
    """CSS 파일을 읽어서 <style> 로 적용 (파일을 매번 읽으므로 CSS 수정 후 새로고침만 하면 반영)"""
    if css_path.exists():
        css = css_path.read_text(encoding="utf-8")
        st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


load_page_css(CSS_PATH)


def season_label(today=None):
    """EPL 시즌 표시 (8월 시작) 예) 2026년 12월 → 2026/27"""
    today = today or date.today()
    start = today.year if today.month >= 8 else today.year - 1
    return f"{start}/{(start + 1) % 100:02d}"


# ① 페이지 제목 (화면 설계: LEAGUE EXPLORER / 리그의 흐름을 한눈에)
st.markdown(
    "<div class='league-head'>"
    "<div>"
    "<div class='league-eyebrow'>LEAGUE EXPLORER</div>"
    "<div class='league-title'>리그의 흐름을 한눈에</div>"
    "<div class='league-sub'>팀을 선택하면 해당 팀의 일정과 순위, 선수 기록을 강조해서 볼 수 있어요.</div>"
    "</div>"
    f"<div class='league-season'>Premier League · {season_label()} 시즌</div>"
    "</div>",
    unsafe_allow_html=True
)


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

# [수정] 왼쪽: 일정/순위 전환 / 오른쪽: 팀 선택(좁게) + 새로고침 아이콘
col1, col2, col3 = st.columns([5.5, 2, 0.35], vertical_alignment="center")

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
    refresh = st.button(
        ":material/refresh:",
        key="league_refresh",
        help="새로고침 (최신 일정/순위 다시 불러오기)",
    )
    if refresh:
        clear_api_cache()


# ----------------------------------------------------------------------
# 일정 화면
# ----------------------------------------------------------------------
def show_fixtures():
    today = date.today()

    # [수정] 기간 선택은 왼쪽 좁은 칸 (화면 전체 너비 X)
    period_col, _ = st.columns([1.3, 3])
    with period_col:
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

    weekdays = ["월", "화", "수", "목", "금", "토", "일"]

    for day in data["days"]:
        # [수정] 날짜 제목: 2026-12-03 → 12.03 (수)  (스타일: league.css .league-date)
        day_date = date.fromisoformat(day["date"])
        st.markdown(
            f"<div class='league-date'>{day_date:%m.%d} "
            f"<span>({weekdays[day_date.weekday()]}) · {len(day['matches'])}경기</span></div>",
            unsafe_allow_html=True
        )

        for match in day["matches"]:
            # [수정] card_key → league.css 의 경기 카드 스타일 연결
            show_match_card(match, card_key=f"league_match_{match['match_id']}")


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

    # [수정] 왼쪽: 순위표 / 오른쪽: 골·어시스트 TOP 5
    table_col, side_col = st.columns([2.4, 1], gap="large")

    with side_col:
        show_top_players()
        st.write("")  # 간격
        with st.container(border=True):
            # [추가] 프리미어리그 공용 댓글
            show_comments(
                target_type="league",
                target_id="premier-league"
            )

    with table_col:
        show_standing_rows(data)

def change_standings_page(direction):
    st.session_state.league_standings_page += direction

@st.fragment
def show_standing_rows(data):
    """순위표: 한 페이지에 10개 팀씩 표시"""
    rows = data.get('rows', [])
    page_size = 10
    total_pages = max(1, (len(rows) + page_size - 1) // page_size)

    page_key = 'league_standings_page'

    if page_key not in st.session_state:
        st.session_state[page_key] = 1

    current_page = max(1, min(st.session_state[page_key], total_pages))
    st.session_state[page_key] = current_page

    prev_col, page_col, next_col = st.columns([1, 1.2, 1])
    with prev_col:
        if st.button('◀ 이전', key='standings_prev',
                     disabled=current_page == 1, use_container_width=True,
                     on_click=change_standings_page, args=(-1,)):
            current_page -= 1
    with page_col:
        st.markdown(f"<div class='league-page' style='text-align:center;padding-top:8px;'>"
            f"<b>{current_page}</b> / {total_pages} 페이지</div>",
            unsafe_allow_html=True)
    with next_col:
        st.button('다음 ▶', key='standings_next', disabled=current_page == total_pages,
            use_container_width=True, on_click=change_standings_page, args=(1,))

    start = (current_page - 1) * page_size
    end = start + page_size

    for row in rows[start:end]:
        team = row['team']

        is_selected = row['is_my_team']
        # 선택한 팀 줄 강조 (스타일: league.css 의 .st-key-selected-team-card)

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


# ----------------------------------------------------------------------
# [수정] 골 / 어시스트 TOP 5 (오른쪽 좁은 칸)
#   st.columns 는 한 단계까지만 중첩 가능 → 선수 줄은 columns 대신 HTML 로 표시
# ----------------------------------------------------------------------


def player_rows_html(players, key):
    """선수 목록 → HTML (순위 | 이름 / 팀 | 기록)"""
    if not players:
        return "<div class='tp-row'>기록이 없습니다</div>"

    rows = []
    for player in players:
        is_selected = selected_team_id and player["team"]["team_id"] == selected_team_id
        name = html.escape(player["name"] or "-")
        team = html.escape(player["team"]["name"] or "-")

        rows.append(
            f"<div class='tp-row'>"
            f"<span class='tp-rank'>{player['rank']}</span>"
            f"<span class='tp-name'><b class='{'tp-mine' if is_selected else ''}'>{name}</b><small>{team}</small></span>"
            f"<span class='tp-stat'>{player[key]}</span>"
            f"</div>"
        )
    return "".join(rows)


def show_top_players():
    data, error = get_top_players(5, refresh)

    with st.container(border=True, key="league_top_players"):
        st.markdown("**골/어시스트 TOP 5**")

        if error:
            st.caption(error)
            return

        goal_col, mid,assist_col = st.columns([10, 0.1, 10])

        with goal_col:
            st.markdown("<div class='tp-head'>골</div>" + player_rows_html(data["goals"], "goals"),
                        unsafe_allow_html=True)

        with mid:
            st.html(
                '''
                <div style=
                "border-left: 1px solid #29353c; 
                height: 250px; margin: auto;">
                </div>
                '''
            )

        with assist_col:
            st.markdown("<div class='tp-head'>어시스트</div>" + player_rows_html(data["assists"], "assists"),
                        unsafe_allow_html=True)

        st.caption("선택한 팀 선수는 라임색 · 어시스트는 득점 상위 100명 기준")


# ----------------------------------------------------------------------
if view == "일정":
    show_fixtures()
else:
    show_standings()