
# streamlit 실행 및 login, signup 기능
# python -m streamlit run src/frontend/app.py

import sys

import bcrypt
import psycopg
import streamlit as st

from pathlib import Path
from common.style import hide_sidebar

# 프로젝트 루트 경로
ROOT_DIR = Path(__file__).resolve().parents[2]

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

# 기존 DB 설정 재사용
from src.backend.database.db import DATABASE_URL, SQL_DIR

# 프리미어리그 로고이미지 경로 설정
IMAGE_PATH = Path(__file__).resolve().parents[0] / "image" / 'logo_dark.png'


# CSS 파일 경로
CSS_PATH = Path(__file__).resolve().parent / "styles" / "login.css"

# Streamlit 기본 설정
st.set_page_config(
    page_title="축구 승부 예측 서비스",
    page_icon="⚽",
    layout="wide"
)

hide_sidebar()  # 사이드바 숨김

# CSS 적용
if CSS_PATH.exists():
    with open(CSS_PATH, "r", encoding="utf-8") as file:
        css = file.read()

    st.markdown(
        f"<style>{css}</style>",
        unsafe_allow_html=True
    )

from common.session import clear_login_cookie, watch_server_restart

if st.query_params.get('restart') == '1':
    st.session_state.clear()
    st.session_state['_explicit_logout'] = True
    clear_login_cookie()
    st.query_params.clear()

watch_server_restart()


@st.dialog("회원가입")
def signup_dialog():

    st.subheader("새 계정 만들기")

    username = st.text_input("아이디").strip()
    nickname = st.text_input("닉네임").strip()
    password = st.text_input("비밀번호", type="password")
    password_check = st.text_input("비밀번호 확인", type="password")

    if st.button("회원가입", use_container_width=True, key="signup_submit"):

        if not username or not nickname or not password or not password_check:
            st.warning("모든 항목을 입력해주세요.")

        elif password != password_check:
            st.warning("비밀번호가 일치하지 않습니다.")

        else:
            try:
                # 1. 비밀번호 암호화
                password_hash = bcrypt.hashpw(
                    password.encode("utf-8"),
                    bcrypt.gensalt()
                ).decode("utf-8")

                # 2. 기존 회원가입 SQL 파일 읽기
                sql_path = SQL_DIR / "insert_users.sql"

                with open(sql_path, "r", encoding="utf-8") as file:
                    sql = file.read()

                # 3. DB 저장
                with psycopg.connect(DATABASE_URL) as conn:
                    conn.execute(
                        sql,
                        (username, nickname, password_hash)
                    )

                st.success("회원가입이 완료되었습니다!")

            except psycopg.errors.UniqueViolation:
                st.error("이미 사용 중인 아이디 또는 닉네임입니다.")

            except Exception as e:
                st.error(f"회원가입 오류: {e}")


# 로그인 처리
def login_user(username, password):

    if not DATABASE_URL:
        raise ValueError("DATABASE_URL을 확인해주세요.")

    # 기존 login_user.sql 파일 읽기
    sql_path = SQL_DIR / "login_user.sql"

    with open(sql_path, "r", encoding="utf-8") as file:
        sql = file.read()

    # DB 조회
    with psycopg.connect(DATABASE_URL) as conn:
        user = conn.execute(
            sql,
            (username,)
        ).fetchone()

    # 아이디가 존재하지 않는 경우
    if user is None:
        return None

    # DB에 저장된 비밀번호 해시
    password_hash = user[3]

    # 비밀번호 검증
    if bcrypt.checkpw(
        password.encode("utf-8"),
        password_hash.encode("utf-8")
    ):

        return {
            "user_id": str(user[0]),
            "username": user[1],
            "nickname": user[2]
        }

    return None


# 사용자가 선택한 MY TEAM ID 조회
def get_my_team_external_id(user_id):

    sql_path = SQL_DIR / "get_user_team.sql"

    with open(sql_path, "r", encoding="utf-8") as file:
        sql = file.read()

    with psycopg.connect(DATABASE_URL) as conn:
        user_team = conn.execute(
            sql,
            (user_id,)
        ).fetchone()

    # 팀을 아직 선택하지 않은 경우
    if user_team is None:
        return None

    return user_team[0]


# 로그인 상태 초기화
if "login_user" not in st.session_state:
    st.session_state.login_user = None

if "nickname" not in st.session_state:
    st.session_state.nickname = None

if "guest" not in st.session_state:
    st.session_state.guest = False

if "my_team_external_id" not in st.session_state:
    st.session_state.my_team_external_id = None

if "change_my_team" not in st.session_state:
    st.session_state.change_my_team = False


from common.session import restore_login, persist_login

if restore_login() or st.session_state.get('login_user'):
    persist_login()
    st.switch_page('pages/myteam.py')


# 좌우 화면 분할
left, right = st.columns(
    [1.25, 1],
    gap="large"
)


# 왼쪽 : 서비스 소개
with left:
    st.markdown(
        '<p class="home-neon-text">YOUR CLUB. YOUR GAME.</p>',
        unsafe_allow_html=True
    )

    st.title("경기가 끝나도,")
    st.title("우리의 축구는 계속된다.")

    st.write(
        "내 팀의 소식부터 경기 예측까지, "
        "축구의 모든 순간을 함께하세요."
    )

    st.markdown(
        '<p class="home-main-text">THIS IS YOUR HOME.</p>',
        unsafe_allow_html=True
    )

    st.write("PREMIER LEAGUE")

    st.image(
        str(IMAGE_PATH),
        width=400,
        use_container_width=False
    )


# 오른쪽 : 로그인 UI
with right:
    with st.container(key="login-card"):

        st.markdown(
            '<p class="kick-off-text">KICK OFF</p>',
            unsafe_allow_html=True
        )

        st.header("반가워요, 축구 팬!")
        st.caption("로그인하고 축구의 모든 순간을 즐겨보세요.")

        # 로그인 입력
        with st.form("login_form"):
            username = st.text_input(
                "아이디",
                placeholder="아이디를 입력하세요"
            )

            password = st.text_input(
                "비밀번호",
                type="password",
                placeholder="비밀번호를 입력하세요"
            )

            login_btn = st.form_submit_button(
                "로그인",
                use_container_width=True
            )

        # 로그인 버튼 이벤트
        if login_btn:
            if not username.strip() or not password:
                st.warning("아이디와 비밀번호를 확인해주세요.")

            else:
                try:
                    user = login_user(
                        username.strip(),
                        password
                    )

                    if user:
                        # 로그인 사용자 정보 저장
                        st.session_state.pop('_explicit_logout', None)
                        st.session_state.login_user = user
                        st.session_state.nickname = user["nickname"]

                        # 회원 로그인 상태 설정
                        st.session_state.guest = False
                        st.session_state.change_my_team = False

                        # DB에서 기존 MY TEAM ID 조회
                        my_team_id = get_my_team_external_id(user["user_id"])

                        # 세션에 MY TEAM ID 저장
                        st.session_state.my_team_external_id = my_team_id

                        # MY TEAM 페이지 이동
                        persist_login()
                        st.switch_page("pages/myteam.py")

                    else:
                        st.error(
                            "아이디 또는 비밀번호가 올바르지 않습니다."
                        )

                except Exception as e:
                    st.error(f"로그인 처리 오류: {e}")

        # 비회원 / 회원가입 버튼
        col1, col2 = st.columns(2)

        with col1:
            if st.button(
                "비회원 로그인",
                use_container_width=True
            ):
                st.session_state.pop("_explicit_logout", None)
                st.session_state.login_user = None
                st.session_state.nickname = None
                st.session_state.my_team_external_id = None
                st.session_state.guest = True
                st.session_state.change_my_team = False

                st.switch_page("pages/league.py")

        with col2:
            if st.button(
                "회원가입",
                use_container_width=True
            ):
                signup_dialog()

        # 기타 안내
        st.write("")
        st.caption("아이디 찾기  |  비밀번호 찾기")
        st.caption(
            "※ 아이디 및 비밀번호 찾기는 추후 구현 예정입니다."
        )
        st.caption("회원 가입시 인증 추가 // 보완점")
