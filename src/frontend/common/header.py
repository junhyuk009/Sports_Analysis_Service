# 상단바 생성
import streamlit as st
from common.session import (
    show_activity_monitor,
    logout_user
)

def show_header(show_monitor=True):

    cols = st.columns(
        [3.5, 1.5, 1.5, 1.5, 1.5, 1.5, 1.5, 2, 2.5]
    )

    # 1. 로고
    with cols[0]:
        st.markdown("**TOUCHLINE** `FOOTBALL`")

    # 2. 네비게이션
    with cols[1]:
        st.page_link("pages/myteam.py", label="MY TEAM")

    with cols[2]:
        st.page_link("pages/league.py", label="리그 & 팀")

    with cols[3]:
        st.page_link("pages/live.py", label="실시간 중계")

    with cols[4]:
        st.page_link("pages/gpt_search.py", label="AI 검색")

    with cols[5]:
        st.page_link("pages/prediction.py", label="승부 예측")

    with cols[6]:
        st.page_link('pages/dubbing.py', label='하이라이트 더빙')

    # 3. 닉네임
    nickname = st.session_state.get("nickname")

    with cols[7]:

        if nickname:
            st.page_link(
                "pages/myteam.py",
                label=f"{nickname} 님 · MY"
            )

        else:
            if st.button("로그인"):
                logout_user()

    # 4. 타이머 + 로그아웃
    with cols[8]:

        if nickname:

            timer_col, logout_col = st.columns([1, 1.5])

            with timer_col:
                if show_monitor:
                    show_activity_monitor()

            with logout_col:
                if st.button("로그아웃", key="header_logout"):
                    logout_user()
