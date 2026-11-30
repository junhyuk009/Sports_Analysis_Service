import streamlit as st

def show_header():
    # 가로 영역을 10개 칸으로 분할
    cols = st.columns([2.5, 0.5, 1.5, 1.5, 1.5, 1.5, 1.5, 0.5, 1.5, 1])

    # 1. 좌측: 로고 및 슬로건
    with cols[0]:
        st.markdown("**TOUCHLINE** `FOOTBALL`")

    # 2. 중앙: 5개 네비게이션 메뉴
    with cols[2]:
        st.page_link("pages/myteam.py", label="MY TEAM")
    with cols[3]:
        st.page_link("pages/league.py", label="리그 & 팀")
    with cols[4]:
        st.page_link("pages/live.py", label="실시간 중계")
    with cols[5]:
        st.page_link("pages/gpt_search.py", label="AI 검색")
    with cols[6]:
        st.page_link("pages/prediction.py", label="승부 예측")

    # 3. 우측: 닉네임 및 로그아웃
    with cols[8]:
        nickname = st.session_state.get("nickname")

        if nickname:
            st.page_link("pages/myteam.py", label=f"{nickname} 님 · MY")
        else:
            if st.button("로그인"):
                st.session_state.login_user = None
                st.session_state.nickname = None
                st.session_state.guest = False
                st.session_state.change_my_team = False

                st.switch_page("app.py")

    # 4. 로그아웃 버튼
    with cols[9]:
        if nickname:
            if st.button("로그아웃"):
                st.session_state.login_user = None
                st.session_state.nickname = None
                st.session_state.my_team_external_id = None
                st.session_state.guest = False
                st.session_state.change_my_team = False

                st.switch_page("app.py")
