# 팀 상세정보 페이지 <<>> 선수 상세정보 페이지

import os
from datetime import date, timedelta
import streamlit as st
import requests
from common.header import show_header
from common.style import hide_sidebar
from src.backend.logic.dubbing_logic import show_highlight_dubbing
from pathlib import Path

CSS_PATH = Path(__file__).resolve().parents[1] / "styles" / "team_style.css"

st.html(f"<style>{CSS_PATH.read_text(encoding='utf-8')}</style>")

PAGE_SIZE = 10

# FastAPI 주소
API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000")

show_header(show_monitor=False) # 상단 바
hide_sidebar() # 사이드바 숨김

st.set_page_config(
    page_title="Team Information",
    layout="wide",
    initial_sidebar_state="collapsed"
)

@st.cache_data(ttl=300)
def api_get(path: str, params=None):
    response = requests.get(f"{API_BASE_URL}{path}", params=params, timeout=30)
    response.raise_for_status()
    return response.json()

team_id = st.query_params.get('team_id') or st.session_state.get('selected_team_id')
if team_id:
    st.session_state.selected_team_id = team_id

if not team_id:
    st.warning('팀을 먼저 선택해주세요')
    st.stop()

try:
    team = api_get(f"/api/v1/team/db/{team_id}")
    players = api_get(f"/api/v1/players/team/{team_id}")

    standings = api_get('/api/v1/standings')
    today = date.today()
    fixtures = api_get(
        '/api/v1/fixtures',
        params={
            'date_from': (today - timedelta(days=30)).isoformat(),
            'date_to': (today + timedelta(days=30)).isoformat(),
            'team_id': team_id
        }
    )
except requests.RequestException as e:
    st.error(f'팀의 상세 정보를 불러오는데 실패했습니다. {e}')
    st.stop()

team_name = team.get('team_name_ko') or team.get('team_name_en') or '팀 정보'
team_name_en = team.get('team_name_en') or team_name
team_image = team.get('image')

col1, col2 = st.columns([13, 1])
with col1:
    st.title(f"{team_name_en} 상세정보")
with col2:
    if st.button('리그 & 팀', icon=":material/arrow_back:", use_container_width=True):
        st.switch_page('pages/league.py')

def normalize_name(name):
    return str(name or "").strip().lower()


ranking = next(
    (
        row for row in standings.get("rows", [])
        if (
            str(row.get("team", {}).get("team_id")) == str(team_id)
            or normalize_name(row.get("team", {}).get("team_name_en"))
            == normalize_name(team_name_en)
        )
    ),
    None
)

matches = [match for day in fixtures.get('days', []) for match in day.get('matches', [])]
finished = [m for m in matches if m.get('status') == 'FINISHED']
finished.sort(key=lambda m: m.get('kickoff') or '', reverse=True)
upcoming = [m for m in matches if m.get('status') == 'SCHEDULED']
upcoming.sort(key=lambda m: m.get('kickoff') or '')

st.caption(f'리그 & 팀 / Premier League / {team_name}')

with st.container(border=True):
    h_left, h_right = st.columns([4, 2], vertical_alignment='center')
    with h_left:
        logo_col, info_col = st.columns([1, 5], vertical_alignment='center')
        with logo_col:
            if team_image:
                st.image(team_image, width=100)
        with info_col:
            st.title(team_name_en.upper())
            st.caption(team_name)
    with h_right:
        login_user = st.session_state.get('login_user')
        my_team_id = st.session_state.get('my_team_external_id')
        if not login_user:
            st.badge('로그인이 필요한 기능입니다', icon=':material/lock:', color='red')

        elif my_team_id is None:
            st.badge('MY TEAM을 설정해주세요', icon=':material/info:', color='blue')

        elif str(my_team_id) == str(team_id):
            st.badge('나의 응원팀', icon=':material/check:', color='yellow')
        else:
            st.badge('다른 팀을 응원 중입니다', color='orange')

        metric_a, metric_b = st.columns(2)
        metric_a.metric('리그 순위', ranking.get('position', '-') if ranking else '-')
        metric_b.metric('승점', ranking.get('points', '-') if ranking else '-')

left, right = st.columns([2, 1], gap='large')
with left:
    tab_players, dubbing_tab,tab_stats = st.tabs(['선수단', '하이라이트 더빙','팀 기록'])

    with tab_players:
        search_col, filter_col = st.columns([3, 1])
        with search_col:
            keyword = st.text_input('선수 검색', placeholder='선수 이름 검색')
        positions = sorted({str(p.get("position")) for p in players if p.get("position")})
        with filter_col:
            position = st.selectbox('포지션', ['전체', *positions])

        filtered = [
            p  for p in players
            if (not keyword or keyword.lower() in str(p.get('player_ko') or '').lower()
                or keyword.lower() in str(p.get('player_en') or '').lower())
            and (position == '전체' or str(p.get('position')) == position)
        ]
        st.subheader(f'선수단 ({len(filtered)} 명)')

        total_players = len(filtered)
        total_pages = max(1, (total_players + PAGE_SIZE - 1) // PAGE_SIZE)

        page = st.pagination(
            num_pages=total_pages,
            key=f"player_page_{team_id}"
        )

        start = (page - 1) * PAGE_SIZE
        end = start + PAGE_SIZE

        page_players = filtered[start:end]


        with st.container(border=True):
            num_col, name_col, pos_col, country_col, detail_col = st.columns(
                [0.7, 2.5, 1.2, 1.5, 1], vertical_alignment="center"
            )
            num_col.markdown("**등번호**")
            name_col.markdown("**이름**")
            pos_col.markdown('**포지션**')
            country_col.markdown('**국가**')
            detail_col.markdown('**선수 정보**')

        for player in page_players:
            with st.container(border=True):
                num_col, name_col, pos_col, country_col, detail_col = st.columns(
                    [0.7, 2.5, 1.2, 1.5, 1], vertical_alignment="center"
                )
                num_col.markdown(f"**{player.get('number') or '-'}**")
                name_col.markdown(f"**{player.get('player_ko') or player.get('player_en') or '-'}**")
                pos_col.write(player.get("position") or "-")
                country_col.write(player.get("country") or "-")
                if detail_col.button("상세보기", key=f"player_{player['id']}"):
                    st.session_state.selected_player_id = player["id"]
                    st.switch_page(
                        "pages/player.py",
                        query_params={"player_id": player["id"]}
                    )

        st.caption(f"전체 {total_players}명 | {page} / {total_pages} 페이지")

    with dubbing_tab:
        show_highlight_dubbing(
            team_name=team_name_en,
            team_id=team_id
        )

    with tab_stats:
        st.subheader("시즌 팀 기록")

        if not ranking:
            st.info("순위 기록이 없습니다.")

        else:
            # 기존 ranking 데이터 활용
            played = ranking.get("played") or 0
            won = ranking.get("won") or 0
            drawn = ranking.get("draw") or 0
            lost = ranking.get("lost") or 0

            goals_for = ranking.get("goals_for") or 0
            goals_against = ranking.get("goals_against") or 0
            goal_difference = goals_for - goals_against

            # 승무패 비율
            win_rate = (won / played * 100) if played else 0
            draw_rate = (drawn / played * 100) if played else 0
            loss_rate = (lost / played * 100) if played else 0

            # 경기당 평균 골득실
            avg_goal_diff = (
                goal_difference / played if played else 0
            )

            # ---------------------------------------
            # 1. 경기 / 승 / 무 / 패
            # ---------------------------------------
            cards = [
                ("경기", played, "경기", "#f2f5fa"),
                ("승", won, "승", "#b8ee70"),
                ("무", drawn, "무", "#f2c36b"),
                ("패", lost, "패", "#fa8181"),
            ]

            cols = st.columns(4, gap="small")

            for col, (label, value, unit, color) in zip(cols, cards):
                with col:
                    st.markdown(
                        f"""
                        <div class="season-card">
                            <div class="season-label">{label}</div>
                            <span class="season-number"
                                  style="color:{color};">{value}</span>
                            <span class="season-unit">{unit}</span>
                        </div>
                        """,
                        unsafe_allow_html=True
                    )

            # ---------------------------------------
            # 2. 승무패 비율
            # ---------------------------------------
            st.html(
                f"""
                <div class="season-panel">
                    <div style="
                        display:flex;
                        justify-content:space-between;
                        align-items:center;
                        gap:12px;
                        margin-bottom:14px;
                    ">
                        <span class="season-panel-title"
                              style="margin-bottom:0;">
                            승무패 비율
                        </span>
                        <span style="
                            color:#b8ee70;
                            font-size:15px;
                            font-weight:700;
                        ">
                            승률 {win_rate:.1f}%
                        </span>
                    </div>

                    <div class="season-ratio-bar">
                        <div style="
                            width:{win_rate}%;
                            background:#94d35c;
                        "></div>
                        <div style="
                            width:{draw_rate}%;
                            background:#e4b85e;
                        "></div>
                        <div style="
                            width:{loss_rate}%;
                            background:#dc6c72;
                        "></div>
                    </div>

                    <div class="season-legend">
                        <span style="color:#94d35c;">
                            ● {won}승 · {win_rate:.1f}%
                        </span>
                        <span style="color:#e4b85e;">
                            ● {drawn}무 · {draw_rate:.1f}%
                        </span>
                        <span style="color:#dc6c72;">
                            ● {lost}패 · {loss_rate:.1f}%
                        </span>
                    </div>
                </div>
                """,
            )

            # ---------------------------------------
            # 3. 득점 / 실점 / 골득실
            # ---------------------------------------
            total_goals = goals_for + goals_against

            goal_for_rate = (
                goals_for / total_goals * 100
                if total_goals else 0
            )
            goal_against_rate = (
                goals_against / total_goals * 100
                if total_goals else 0
            )

            left_goal, right_goal = st.columns(2, gap="small")

            with left_goal:
                st.html(
                    f"""
                    <div class="season-panel">
                        <div class="season-label">득점 / 실점</div>

                        <div style="display:flex;
                                    align-items:baseline;
                                    gap:14px;">
                            <span class="season-number"
                                  style="color:#b8ee70;">
                                {goals_for}
                            </span>
                            <span style="color:#758093;">/</span>
                            <span class="season-number"
                                  style="color:#fa8787;">
                                {goals_against}
                            </span>
                        </div>

                        <div class="season-goal-bar">
                            <div style="
                                width:{goal_for_rate}%;
                                background:#94d35c;
                            "></div>
                            <div style="
                                width:{goal_against_rate}%;
                                background:#dc6c72;
                            "></div>
                        </div>
                    </div>
                    """,
                )

            with right_goal:
                diff_color = (
                    "#b8ee70" if goal_difference > 0
                    else "#fa8787" if goal_difference < 0
                    else "#f2f5fa"
                )

                st.html(
                    f"""
                    <div class="season-panel">
                        <div class="season-label">골득실</div>

                        <div class="season-number"
                             style="color:{diff_color};">
                            {goal_difference:+d}
                        </div>

                        <div style="
                            font-size:13px;
                            color:#8996a5;
                            margin-top:7px;
                        ">
                            경기당 평균 {avg_goal_diff:+.2f}골
                        </div>
                    </div>
                    """,
                )

with right:
    with st.container(border=True):
        st.subheader("최근 경기 결과")
        if not finished:
            st.caption("최근 종료된 경기가 없습니다.")
        for match in finished[:3]:
            home = match.get("home_team") or {}
            away = match.get("away_team") or {}
            st.write(
                f"{match.get('date', '-')} · {home.get('name', '-')} "
                f"**{match.get('home_score', '-')} : {match.get('away_score', '-')}** "
                f"{away.get('name', '-')}"
            )

    with st.container(border=True):
        st.subheader("다음 경기")
        if upcoming:
            match = upcoming[0]
            home = match.get("home_team") or {}
            away = match.get("away_team") or {}
            st.markdown(f"**{home.get('name', '-')} vs {away.get('name', '-')}**")
            st.caption(f"{match.get('date', '-')} · {match.get('time', '-')}")
        else:
            st.info("조회 기간에 예정된 경기가 없습니다.")

    if fixtures.get("is_stale"):
        st.warning("경기 정보는 마지막으로 저장된 데이터일 수 있습니다.")















































































































