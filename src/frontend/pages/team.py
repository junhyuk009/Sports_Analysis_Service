# 팀 상세정보 페이지 <<>> 선수 상세정보 페이지

import os
from datetime import date, timedelta

import streamlit as st
import requests
import psycopg
from pathlib import Path
from common.header import show_header
from common.style import hide_sidebar

PAGE_SIZE = 10

# FastAPI 주소
API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000")

show_header() # 상단 바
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

col1, col2 = st.columns([16, 1])
with col1:
    st.title(f"{team_name_en} 상세정보")
with col2:
    if st.button('← 리그 & 팀'):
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
        fav = str(st.session_state.get('my_team_external_id')) == str(team_id)
        if fav and st.session_state.get('login_user'):
            st.badge('나의 응원팀',icon=":material/check:", color='yellow')
        elif st.session_state.get('login_user'):
            st.badge('다른 팀을 응원 중 입니다.', color='orange')
        else:
            st.badge('로그인 후 사용 가능', color='red')

        metric_a, metric_b = st.columns(2)
        metric_a.metric('리그 순위', ranking.get('position', '-') if ranking else '-')
        metric_b.metric('승점', ranking.get('points', '-') if ranking else '-')

left, right = st.columns([2, 1], gap='large')
with left:
    tab_players, tab_results, tab_stats = st.tabs(['선수단', '경기 결과', '팀 기록'])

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
                    st.switch_page("pages/player.py")






        st.caption(f"전체 {total_players}명 | {page} / {total_pages} 페이지")

    with tab_results:
        st.subheader('최근 경기 결과')
        if not finished:
            st.info('조회 기간에 종료된 경기가 없습니다')
        else:
            for match in finished[:10]:
                home = match.get("home_team") or {}
                away = match.get("away_team") or {}
                with st.container(border=True):
                    st.caption(f"{match.get('date', '-')} · 경기 종료")
                    col1, col2, col3 = st.columns([2, 1, 2])
                    with col1:
                        st.markdown(f"**{home.get('name') or '-'}**")
                    with col2:
                        st.markdown(f"### {match.get('home_score')} : {match.get('away_score')}")
                    with col3:
                        st.markdown(f"**{away.get('name') or '-'}**")

    with tab_stats:
        st.subheader("시즌 팀 기록")
        if not ranking:
            st.info("순위 기록이 없습니다.")
        else:

            with st.container(border=True):
                st.subheader('경기 기록')
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("경기", ranking.get("played", 0))
                m2.metric("승", ranking.get("won", 0))
                m3.metric("무", ranking.get("draw", 0))
                m4.metric("패", ranking.get("lost", 0))
            with st.container(border=True):
                st.subheader('득실')
                m5, m6, m7 = st.columns(3)
                m5.metric("득점", ranking.get("goals_for", 0))
                m6.metric("실점", ranking.get("goals_against", 0))
                m7.metric("골득실", ranking.get("goal_difference", 0))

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















































































































