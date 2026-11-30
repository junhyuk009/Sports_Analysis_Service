import streamlit as st
import psycopg
from pathlib import Path
from common.header import show_header
from backend.database.db import DATABASE_URL, SQL_DIR

show_header()

st.markdown("""
    <style>
        [data-testid="stSidebar"] {
            display: none;
        }

        [data-testid="collapsedControl"] {
            display: none;
        }
    </style>
""", unsafe_allow_html=True)


# DB 함수
def execute_sql(filename, params=None, fetch="all"):
    """SQL 파일 실행"""
    sql_path = Path(SQL_DIR) / filename
    sql = sql_path.read_text(encoding="utf-8")

    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)

            if fetch == "one":
                return cur.fetchone()
            if fetch == "all":
                return cur.fetchall()


def get_teams():
    """전체 팀 목록 조회"""
    return execute_sql("get_teams.sql")


def get_user_team(user_id):
    """사용자가 선택한 팀 조회"""
    return execute_sql("get_user_team.sql", (user_id,), fetch="one")


def update_user_team(team_id, user_id):
    """사용자 팀 선택 저장"""
    execute_sql("update_user_team.sql", (team_id, user_id), fetch=None)


# 로그인 상태 확인
login_user = st.session_state.get("login_user")
is_guest = st.session_state.get("guest", False)

# MY TEAM 세션 초기화
if "my_team_external_id" not in st.session_state:
    st.session_state.my_team_external_id = None

# 팀 변경 모드 초기화
if "change_my_team" not in st.session_state:
    st.session_state.change_my_team = False

# 게스트 화면
if is_guest or not login_user:
    st.title("MY TEAM")
    st.warning("MY TEAM은 로그인 이후에 사용가능합니다")

    if st.button("로그인 화면으로 이동", use_container_width=True):
        st.session_state.guest = False
        st.switch_page("app.py")

# 일반 로그인 사용자 화면
else:
    user_id = login_user["user_id"]
    my_team_id = st.session_state.my_team_external_id

    # 페이지 제목 및 팀 변경 버튼
    col1, col2 = st.columns([5, 1])

    with col1:
        st.title("MY TEAM")

    with col2:
        if my_team_id and not st.session_state.change_my_team:
            if st.button("MY TEAM 변경", use_container_width=True):
                st.session_state.change_my_team = True
                st.rerun()

    # 팀 미선택 또는 팀 변경 상태
    if my_team_id is None or st.session_state.change_my_team:
        if my_team_id is None:
            st.subheader("응원하는 팀을 선택해주세요")
        else:
            st.subheader("새로운 응원팀을 선택해주세요")

        teams = get_teams()

        if teams:
            team_options = {
                team[2]: team[0]
                for team in teams
            }

            selected_team_name_ko = st.selectbox(
                "EPL 팀 선택",
                options=list(team_options.keys()),
                index=None,
                placeholder="팀을 선택해주세요"
            )

            col1, col2 = st.columns(2)

            # 팀 선택 완료
            with col1:
                if st.button("팀 선택 완료", use_container_width=True):
                    if selected_team_name_ko is None:
                        st.warning("팀을 선택해주세요.")
                    else:
                        selected_team_id = team_options[selected_team_name_ko]

                        # DB에 팀 ID 저장
                        update_user_team(selected_team_id, user_id)

                        # 세션에도 팀 ID 저장
                        st.session_state.my_team_external_id = selected_team_id

                        # 팀 변경 모드 종료
                        st.session_state.change_my_team = False

                        # st.success("MY TEAM이 설정되었습니다.")
                        st.rerun()

            # 기존 팀이 있는 경우 취소 버튼 표시
            if my_team_id is not None:
                with col2:
                    if st.button("취소", use_container_width=True):
                        st.session_state.change_my_team = False
                        st.rerun()
        else:
            st.error("팀 목록을 불러오지 못했습니다.")

    # 팀을 이미 선택한 경우
    else:
        team_id = my_team_id
