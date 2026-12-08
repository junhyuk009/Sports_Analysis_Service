
# 상단바 생성
import streamlit as st

from pathlib import Path
from urllib.parse import urlparse

from common.session import (
    show_activity_monitor,
    logout_user
)

CSS_PATH = (
    Path(__file__).resolve().parents[1]
    / "styles"
    / "header.css"
)


# 현재 페이지에 맞는 네비게이션 링크 표시
def show_nav_link(col, key, page, label, page_name):
    current_path = urlparse(st.context.url).path.rstrip("/")
    is_active = current_path.endswith(f"/{page_name}")

    container_key = (
        f"header-nav-{key}-active"
        if is_active
        else f"header-nav-{key}"
    )

    with col:
        with st.container(key=container_key):
            st.page_link(page, label=label)


def show_header(show_monitor=True):
    from common.session import persist_login

    # 헤더 CSS 적용
    if CSS_PATH.exists():
        with open(CSS_PATH, "r", encoding="utf-8") as file:
            css = file.read()

        st.markdown(
            f"<style>{css}</style>",
            unsafe_allow_html=True
        )
    else:
        st.warning(f"헤더 CSS 파일을 찾을 수 없습니다: {CSS_PATH}")

    persist_login()
    # Browsers reopen the previous URL after the local server restarts.
    # Require a login or an explicitly selected guest session before rendering it.
    if not st.session_state.get('login_user') and not st.session_state.get('guest'):
        from common.session import redirect_to_login
        redirect_to_login()

    cols = st.columns(
        [3.5, 1.5, 1.5, 1.5, 1.5, 1.5, 1.5, 2, 2.5]
    )

    # 1. 로고
    with cols[0]:
        st.markdown(
            """
            <div class="header-logo">
                <span class="logo-main">TOUCHLINE</span>
                <span class="logo-sub">FOOTBALL</span>
            </div>
            """,
            unsafe_allow_html=True
        )

    # 2. 네비게이션
    show_nav_link(
        cols[1],
        "my-team",
        "pages/myteam.py",
        "MY TEAM",
        "myteam"
    )

    show_nav_link(
        cols[2],
        "league",
        "pages/league.py",
        "리그 & 팀",
        "league"
    )

    show_nav_link(
        cols[3],
        "live",
        "pages/live.py",
        "실시간 중계",
        "live"
    )

    show_nav_link(
        cols[4],
        "ai-search",
        "pages/gpt_search.py",
        "AI 검색",
        "gpt_search"
    )

    show_nav_link(
        cols[5],
        "prediction",
        "pages/prediction.py",
        "승부 예측",
        "prediction"
    )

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
