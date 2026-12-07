"""Streamlit 공통 댓글 컴포넌트.

사용 예:
    show_comments('match', st.session_state.get('selected_match_id'))
    show_comments('team', team_id)

기존 Streamlit 로그인 세션의 login_user['user_id']를 사용합니다.
"""

from uuid import UUID
from pathlib import Path
from functools import lru_cache

import psycopg
from psycopg.rows import dict_row
import streamlit as st

from src.backend.database.db import DATABASE_URL, SQL_DIR

PAGE_SIZE = 5
COMMENTS_CSS_PATH = (
    Path(__file__).resolve().parents[2]
    / 'frontend'
    / "styles"
    / "comments.css"
)

if not COMMENTS_CSS_PATH.is_file():
    st.error(f"댓글 CSS 파일이 없습니다: {COMMENTS_CSS_PATH}")
else:
    st.html(COMMENTS_CSS_PATH)


@lru_cache(maxsize=4)
def _sql(filename: str) -> str:
    """SQL_DIR에 분리한 댓글 SQL 파일을 불러옵니다."""
    return (Path(SQL_DIR) / filename).read_text(encoding="utf-8")

def _get_login_id():
    """현재 로그인한 사용자의 UUID. 비로그인 시 None."""
    login_user = st.session_state.get("login_user")

    if not isinstance(login_user, dict):
        return None
    try:
        return UUID(str(login_user["user_id"]))
    except (KeyError, TypeError, ValueError, AttributeError):
        return None

def _read_comments(target_type: str, target_id: str, page: int):
    """댓글은 캐시하지 않아 다른 사용자의 신규 댓글도 새로고침하면 보입니다."""
    offset = (page - 1) * PAGE_SIZE
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        total = conn.execute(
            _sql("comments_count.sql"),
            (target_type, target_id),
        ).fetchone()["total"]

        comments = conn.execute(
            _sql("comments_select.sql"),
        (target_type, target_id, PAGE_SIZE, offset),
        ).fetchall()
    return total, comments


def _create_comment(user_id, target_type, target_id, content):
    content = content.strip()

    if not 1 <= len(content) <= 500:
        raise ValueError("댓글은 1~500자로 입력해주세요.")

    with psycopg.connect(DATABASE_URL) as conn:
        result = conn.execute(
            _sql("comments_insert.sql"),
            (user_id, target_type, target_id, content),
        ).fetchone()

    return result


def _delete_comment(comment_id: int, user_id: UUID):
    # 삭제는 UI에서 숨기는 것만으로 끝내지 않고 SQL에서도 작성자 검증
    with psycopg.connect(DATABASE_URL) as conn:
        cur = conn.execute(
            _sql("comments_delete.sql"),
            (comment_id, user_id),
        )
        return cur.rowcount == 1


@st.fragment
def show_comments(target_type: str, target_id):
    """동일한 target_type + target_id를 보는 모든 사용자에게 같은 댓글 표시."""
    if target_type not in ("match", "team", "league"):
        st.error("잘못된 댓글 유형입니다.")
        return
    if target_id is None or not str(target_id).strip():
        st.info("댓글을 표시할 경기 또는 팀이 선택되지 않았습니다.")
        return
    target_id = str(target_id).strip()

    user_id = _get_login_id()
    page_key = f"comments_page_{target_type}_{target_id}"
    if page_key not in st.session_state:
        st.session_state[page_key] = 1

    with st.container(key=f"comments_panel_{target_type}_{target_id}"):
        st.subheader("커뮤니티")

        try:
            total, rows = _read_comments(target_type, target_id, st.session_state[page_key])
        except (psycopg.Error, OSError, ValueError) as exc:
            st.error(f"댓글을 불러오지 못했습니다: {exc}")
            return

        total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        if st.session_state[page_key] > total_pages:
            st.session_state[page_key] = total_pages
            total, rows = _read_comments(target_type, target_id, total_pages)

        st.caption(f"댓글 {total}개 · 모든 사용자에게 공개됩니다")

        if user_id is None:
            st.info("댓글을 작성하려면 로그인이 필요합니다. 댓글 조회는 누구나 가능합니다.")
        else:
            with st.form(key=f"comment_form_{target_type}_{target_id}", clear_on_submit=True):
                content = st.text_area(
                    "댓글 작성", placeholder="경기나 팀에 대한 의견을 남겨주세요.",
                    max_chars=500, height=100,
                )
                submitted = st.form_submit_button("댓글 등록", key=f"comment_submit_{target_type}_{target_id}", use_container_width=True)
            if submitted:
                try:
                    _create_comment(user_id, target_type, target_id, content)
                    st.session_state[page_key] = 1
                    st.rerun(scope="fragment")
                except ValueError as exc:
                    st.warning(str(exc))
                except psycopg.Error as exc:
                    st.error(f"댓글 등록 실패: {exc}")

        if not rows:
            st.caption("아직 작성된 댓글이 없습니다.")
        else:
            for row in rows:
                with st.container(border=True, key=f"comment_card_{target_type}_{target_id}_{row['comment_id']}"):
                    col_text, col_btn = st.columns([5, 1], vertical_alignment="center")
                    with col_text:
                        # 닉네임 + 응원팀 이미지
                        with st.container(horizontal=True, vertical_alignment="center"):
                            st.markdown(f"**{row['nickname']}**")

                            if row.get("team_image"):
                                st.image(row["team_image"], width=28)

                        st.caption(row["created_at"].strftime("%Y-%m-%d %H:%M"))
                        st.write(row["content"])

                    with col_btn:
                        if user_id is not None and str(row["user_id"]) == str(user_id):
                            if st.button("삭제", key=f"delete_comment_{row['comment_id']}"):
                                try:
                                    if _delete_comment(row["comment_id"], user_id):
                                        st.rerun(scope="fragment")
                                    else:
                                        st.warning("삭제 권한이 없거나 이미 삭제된 댓글입니다.")
                                except psycopg.Error as exc:
                                    st.error(f"댓글 삭제 실패: {exc}")

        if total_pages > 1:
            left, middle, right = st.columns([1, 2, 1], vertical_alignment="center")
            page = st.session_state[page_key]
            with left:
                if st.button("◀ 이전", disabled=page <= 1, key=f"comment_prev_{target_type}_{target_id}"):
                    st.session_state[page_key] = page - 1
                    st.rerun(scope="fragment")
            with middle:
                st.caption(f"{page} / {total_pages} 페이지")
            with right:
                if st.button("다음 ▶", disabled=page >= total_pages, key=f"comment_next_{target_type}_{target_id}"):
                    st.session_state[page_key] = page + 1
                    st.rerun(scope="fragment")

        if st.button("댓글 새로고침", key=f"comment_refresh_{target_type}_{target_id}"):
            st.rerun(scope="fragment")
