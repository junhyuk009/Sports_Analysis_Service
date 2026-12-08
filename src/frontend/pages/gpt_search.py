# AI 검색 페이지
# - 백엔드 API 연동: POST /ai/ask, GET /ai/history, DELETE /ai/history
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import html
from pathlib import Path
import re
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")

import requests
import streamlit as st
from common.api import API_BASE_URL
from common.header import show_header
from common.style import hide_sidebar
from src.backend.database.db import select_teams

st.set_page_config(
    page_title="축구 승부 예측 서비스",
    page_icon="⚽",
    layout="wide",
)

show_header()  # 상단 바
hide_sidebar()  # 사이드바 숨김

# AI 검색 전용 CSS 로드 (src/frontend/styles/ai_search_ui.css)
AI_CSS_PATH = Path(__file__).resolve().parents[1] / "styles" / "ai_search_ui.css"
if AI_CSS_PATH.exists():
    st.markdown(
        f"<style>{AI_CSS_PATH.read_text(encoding='utf-8')}</style>",
        unsafe_allow_html=True,
    )

MAX_QUESTION_LEN = 200
HISTORY_PAGE_SIZE = 3
HISTORY_MAX_ITEMS = 9
# 2026-2027 시즌 EPL 비소속(강등) 구단 제외 목록 (DB teams 23개 중 20개만 노출)
EXCLUDED_NON_EPL_TEAMS = {
    "Burnley",
    "Wolverhampton Wanderers",
    "West Ham United",
}
EXPLICIT_SCOPE_KEYWORDS = (
    "프리미어리그", "epl", "리그 전체", "전체 순위", "리그 순위",
    "이번 주 빅매치", "이번주 빅매치", "우승 경쟁", "득점왕", "도움왕",
    "레알 마드리드", "레알마드리드", "바르셀로나", "바르사", "바이에른", "뮌헨",
    "psg", "유벤투스", "밀란", "인테르", "나폴리", "도르트문트",
    "울버햄튼", "울버햄프턴", "웨스트햄", "레스터", "번리",
    "아스날", "맨시티", "맨유", "토트넘", "스퍼스", "브라이튼", "에버튼", "풀햄", "선더랜드", "코벤트리",
)
SESSION_DEFAULTS = {
    "ai_question_input": "",
    "ai_pending_question": None,
    "ai_pending_meta": None,
    "ai_future": None,
    "ai_loading": False,
    "ai_last_result": None,
    "ai_error_msg": None,
    "ai_guest_history": [],
    "ai_history_page": 1,
    "ai_confirm_clear": False,
}

SOURCE_LABEL_RULES = (
    (("standings",), "Goal API 실시간 순위표"),
    (("fixtures", "season_matches"), "Goal API 경기 일정"),
    (("recent_results", "matches_in_requested_period"), "Goal API 경기 결과"),
    (("goals_ranking", "assists_ranking"), "Goal API 득점·도움 순위"),
    (("coach", "stadium", "injured_by_team"), "Goal API 구단·부상자 데이터"),
    (("goals_events", "team_statistics"), "Goal API 경기 상세 리포트"),
    (("live_matches",), "Goal API 실시간 라이브"),
    (("analysis_type",), "Goal API 전력·최근 폼 종합 데이터"),
    (("players", "club", "club_profile", "ranking"), "EPL 선수 DB (epl_players.csv)"),
)


# ----------------------------------------------------------------------
# DB / API 헬퍼 함수
# ----------------------------------------------------------------------
# DB teams 테이블에서 2026-2027 EPL 20개 구단만 조회 (강등 3팀 제외)
@st.cache_data(ttl=3600)
def get_teams() -> list[dict]:
    try:
        rows = select_teams()
        return [t for t in rows if t.get("team_name_en") not in EXCLUDED_NON_EPL_TEAMS]
    except Exception:
        return []


# 선택 팀 요약 배지용 순위표 조회 (2분 캐시)
@st.cache_data(ttl=120, show_spinner=False)
def get_standings_map() -> dict:
    try:
        res = requests.get(f"{API_BASE_URL}/api/v1/standings", timeout=5)
        if res.status_code >= 400:
            return {}
        data = res.json()
        rows = data.get("standings") or data.get("rows") or (data if isinstance(data, list) else [])
        return {
            str(tid): row
            for row in rows
            if (tid := (row.get("team") or {}).get("team_id") or row.get("team_id"))
        }
    except Exception:
        return {}


# POST /ai/ask 호출
def ask_ai_api(question: str, team: str | None = None, user_id: str | None = None):
    payload = {"question": question, "team": team, "user_id": user_id}
    try:
        res = requests.post(f"{API_BASE_URL}/ai/ask", json=payload, timeout=60)
    except requests.Timeout:
        return None, "응답 시간이 초과되었습니다. 잠시 후 다시 시도해 주세요."
    except requests.RequestException:
        return None, "백엔드 서버에 연결할 수 없습니다. uvicorn 서버가 실행 중인지 확인해 주세요."

    if res.status_code >= 400:
        try:
            detail = res.json().get("detail")
        except ValueError:
            detail = res.text[:200]
        return None, f"AI 답변을 불러오지 못했습니다. ({res.status_code}) {detail}"

    return res.json(), None


# GET /ai/history 호출
def get_history_api(user_id: str, limit: int = HISTORY_MAX_ITEMS):
    if not user_id:
        return [], None
    try:
        res = requests.get(
            f"{API_BASE_URL}/ai/history",
            params={"user_id": user_id, "limit": limit},
            timeout=15,
        )
    except requests.RequestException:
        return [], "질문 기록을 불러오지 못했습니다. 백엔드 서버 연결을 확인해 주세요."

    if res.status_code >= 400:
        return [], None
    return res.json().get("history", []), None


# DELETE /ai/history 호출 (회원 검색 기록 전체 삭제)
def delete_history_api(user_id: str):
    if not user_id:
        return False, None
    try:
        res = requests.delete(
            f"{API_BASE_URL}/ai/history",
            params={"user_id": user_id},
            timeout=15,
        )
    except requests.RequestException:
        return False, "기록 삭제에 실패했습니다. 백엔드 서버 연결을 확인해 주세요."

    if res.status_code >= 400:
        return False, f"기록 삭제 중 오류가 발생했습니다. ({res.status_code})"
    return True, None


# ----------------------------------------------------------------------
# 텍스트 가공 및 상태 유틸리티
# ----------------------------------------------------------------------
def get_recommended_questions(team_name: str | None) -> list[str]:
    if team_name:
        return [
            f"{team_name} 다음 경기 일정은?",
            f"{team_name} 최근 결과와 순위는?",
            f"{team_name} 감독과 부상자 명단은?",
        ]
    return [
        "이번 주 빅매치는?",
        "이번 시즌 득점·도움 순위 알려줘",
        "현재 우승 경쟁 상황은?",
    ]


def extract_source_labels(sources: list) -> list[str]:
    if not sources:
        return []
    labels = []
    for src in sources:
        if not isinstance(src, dict):
            continue
        if "rankings" in src:
            labels.append(f"Goal API {src.get('ranking_type', '선수 스탯 순위')}")
        for keys, label in SOURCE_LABEL_RULES:
            if any(k in src for k in keys):
                labels.append(label)
    return list(dict.fromkeys(labels)) or ["2026-2027 EPL 실데이터"]


def clean_answer_markdown(answer_text: str) -> str:
    if not answer_text:
        return ""
    text = re.sub(r"<br\s*/?>", " / ", answer_text, flags=re.IGNORECASE)
    text = re.sub(r"</?(?:b|strong)>", "**", text, flags=re.IGNORECASE)
    return re.sub(r"</?(?:p|div|span|ul|ol|li)[^>]*>", "", text, flags=re.IGNORECASE)


def extract_summary(answer_text: str, max_len: int = 85) -> str:
    summary_lines = []
    for raw_line in clean_answer_markdown(answer_text).splitlines():
        line = raw_line.strip()
        if not line or line.startswith("|") or set(line) <= {"-", ":", "|", " "}:
            continue
        cleaned = re.sub(r"^\d+\.\s*", "", re.sub(r"[#*_`]+", "", line).strip())
        if cleaned:
            summary_lines.append(cleaned)
        if len(summary_lines) >= 2:
            break
    summary = " ".join(summary_lines)
    return summary[:max_len].rstrip() + "..." if len(summary) > max_len else summary


# AI 요청 중복 실행 방지용 공용 스레드풀
@st.cache_resource
def _get_executor() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(max_workers=2)


# 추천 질문 클릭 시 바로 검색하지 않고 입력칸에만 채워넣기
def _trigger_recommended(question_text: str):
    if st.session_state.get("ai_loading") or st.session_state.get("ai_future") is not None:
        return
    st.session_state.ai_question_input = question_text
    st.session_state.ai_error_msg = None


def init_session_state():
    for key, default_val in SESSION_DEFAULTS.items():
        if key not in st.session_state:
            st.session_state[key] = list(default_val) if isinstance(default_val, list) else default_val


# ----------------------------------------------------------------------
# 화면 섹션 렌더 함수
# ----------------------------------------------------------------------
def render_team_selector(my_team_id: str | None) -> str | None:
    teams = get_teams()
    team_map: dict[str, dict] = {str(t["team_id"]): t for t in teams}
    team_names: dict[str, str] = {str(t["team_id"]): (t["team_name_ko"] or t["team_name_en"]) for t in teams}
    team_options: list[str | None] = [None, *team_names.keys()]

    # 로그인 회원의 마이팀이 바뀌었거나 최초 진입 시 기본값 반영
    if (
        "ai_selected_team_id" not in st.session_state
        or st.session_state.get("ai_last_my_team_id") != my_team_id
    ):
        st.session_state.ai_last_my_team_id = my_team_id
        st.session_state.ai_selected_team_id = my_team_id if my_team_id in team_options else None

    sel_col, info_col = st.columns([2, 5], vertical_alignment="top")
    with sel_col:
        selected_team_id = st.selectbox(
            "팀 선택",
            options=team_options,
            index=(
                team_options.index(st.session_state.ai_selected_team_id)
                if st.session_state.ai_selected_team_id in team_options
                else 0
            ),
            format_func=lambda tid: "전체 팀 (EPL)" if tid is None else team_names[tid],
            key="ai_team_selectbox",
            label_visibility="collapsed",
            disabled=st.session_state.ai_loading,
        )
        st.session_state.ai_selected_team_id = selected_team_id

    selected_team_name = team_names.get(selected_team_id) if selected_team_id else None

    # 드롭다운 옆 선택 팀 한 줄 요약 배지 (로고 + 현재 순위·승점·전적)
    with info_col:
        if selected_team_id and selected_team_name:
            logo_url = team_map.get(selected_team_id, {}).get("image") or ""
            st_row = get_standings_map().get(str(selected_team_id))
            logo_html = (
                f'<img src="{html.escape(logo_url, quote=True)}" '
                'style="width:24px; height:24px; object-fit:contain; border-radius:4px;">'
                if logo_url
                else ""
            )
            if st_row and st_row.get("position") is not None:
                stat_html = (
                    f'<span class="ai-rank-badge">{st_row.get("position")}위</span>'
                    f'<span class="ai-team-meta">승점 <b style="color:#EDF2F3;">{st_row.get("points", "-")}점</b> '
                    f'· {st_row.get("played", 0)}경기 {st_row.get("won", 0)}승 '
                    f'{st_row.get("draw", 0)}무 {st_row.get("lost", 0)}패</span>'
                )
            else:
                stat_html = '<span class="ai-team-meta">2026-2027 Premier League</span>'

            st.markdown(
                f'<div class="ai-team-pill">{logo_html}'
                f'<b>{html.escape(selected_team_name)}</b>{stat_html}</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div class="ai-team-pill">'
                '<span class="ai-season-dot"></span>'
                '<b>2026-2027 Premier League</b>'
                '<span class="ai-team-meta">· 20개 구단 · 402명 선수 실데이터 연동</span></div>',
                unsafe_allow_html=True,
            )

    return selected_team_name


def render_search_bar(selected_team_name: str | None):
    placeholder_text = (
        f"{selected_team_name}의 최근 경기력과 다음 경기 일정을 알려줘 (최대 200자)"
        if selected_team_name
        else "예: 이번 주 빅매치는? / 홀란드 이번 시즌 몇 골 넣었어? (최대 200자)"
    )

    with st.form("ai_search_form", clear_on_submit=False):
        input_col, btn_col = st.columns([5.2, 1.3])
        with input_col:
            question_input = st.text_input(
                "질문 입력",
                key="ai_question_input",
                max_chars=MAX_QUESTION_LEN,
                placeholder=placeholder_text,
                label_visibility="collapsed",
                disabled=st.session_state.ai_loading,
            )
        with btn_col:
            submitted = st.form_submit_button(
                "AI에게 질문하기 ↑",
                type="primary",
                use_container_width=True,
                disabled=st.session_state.ai_loading,
            )

    if submitted:
        cleaned = question_input.strip()
        if not cleaned:
            st.session_state.ai_error_msg = "질문 내용을 입력해 주세요."
        elif len(cleaned) > MAX_QUESTION_LEN:
            st.session_state.ai_error_msg = f"질문은 최대 {MAX_QUESTION_LEN}자까지 입력할 수 있습니다."
        else:
            st.session_state.ai_error_msg = None
            st.session_state.ai_pending_question = cleaned

    # 추천 질문 3개 (선택 팀에 맞춰 문구 변경, 라벨을 첫 번째 버튼 바로 왼쪽에 밀착)
    rec_questions = get_recommended_questions(selected_team_name)
    r_label_col, r_col1, r_col2, r_col3, _ = st.columns(
        [0.42, 1.5, 1.8, 1.7, 2.58],
        gap="small",
        vertical_alignment="center",
    )
    with r_label_col:
        st.markdown('<span class="ai-rec-label">추천 질문</span>', unsafe_allow_html=True)
    for idx, (col, q_text) in enumerate(zip((r_col1, r_col2, r_col3), rec_questions)):
        with col:
            st.button(
                q_text,
                key=f"rec_q_{idx}",
                use_container_width=True,
                disabled=st.session_state.ai_loading,
                on_click=_trigger_recommended,
                args=(q_text,),
            )


def process_pending_search(selected_team_name: str | None, user_id: str | None):
    if st.session_state.ai_pending_question and st.session_state.ai_future is None:
        pending_q = st.session_state.ai_pending_question
        st.session_state.ai_pending_question = None
        st.session_state.ai_loading = True
        st.session_state.ai_pending_meta = {"question": pending_q, "team": selected_team_name}
        st.session_state.ai_future = _get_executor().submit(
            ask_ai_api, pending_q, selected_team_name, user_id
        )
        st.rerun()

    if st.session_state.ai_future is None:
        return

    with st.spinner("TOUCHLINE AI가 2026-2027 EPL 실데이터를 조회·분석 중입니다..."):
        data, err = st.session_state.ai_future.result()

    meta = st.session_state.ai_pending_meta or {}
    asked_q, asked_team = meta.get("question", ""), meta.get("team")

    st.session_state.ai_future = None
    st.session_state.ai_pending_meta = None
    st.session_state.ai_loading = False

    if err:
        st.session_state.ai_error_msg = err
    elif data:
        st.session_state.ai_error_msg = None
        q_low = asked_q.lower()
        q_ns = q_low.replace(" ", "")
        all_teams = get_teams()
        has_explicit_scope = (
            any(k in q_low for k in EXPLICIT_SCOPE_KEYWORDS)
            or any(
                (t.get("team_name_ko") and t["team_name_ko"].replace(" ", "") in q_ns)
                or (t.get("team_name_en") and len(t["team_name_en"]) >= 4 and t["team_name_en"].lower().replace(" ", "") in q_ns)
                for t in all_teams
            )
        )
        display_q = (
            f"[{asked_team}] {asked_q}"
            if asked_team and not has_explicit_scope and asked_team not in asked_q
            else asked_q
        )
        result_item = {
            "question": display_q,
            "team": asked_team,
            "intent": data.get("intent", "AI_SEARCH"),
            "answer": data.get("answer", ""),
            "sources": data.get("sources") or [],
            "created_at": data.get("created_at") or datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S"),
        }
        st.session_state.ai_last_result = result_item
        st.session_state.ai_history_page = 1

        # 비회원인 경우 현재 세션에 최근 9건 보관 (동일 질문은 최신 1건으로 갱신)
        if not user_id:
            q_norm = " ".join(display_q.strip().split())
            st.session_state.ai_guest_history = [
                h for h in st.session_state.ai_guest_history
                if " ".join(str(h.get("question", "")).strip().split()) != q_norm
            ]
            st.session_state.ai_guest_history.insert(0, result_item)
            st.session_state.ai_guest_history = st.session_state.ai_guest_history[:HISTORY_MAX_ITEMS]

    st.rerun()


def render_answer_card():
    with st.container(border=True, key="ai_answer_card"):
        result = st.session_state.ai_last_result

        if not result:
            st.markdown(
                '<div class="ai-card-top">'
                '<span class="ai-badge">TOUCHLINE AI</span>'
                '<span class="ai-time">2026-2027 EPL LIVE DATA</span>'
                '</div>'
                '<div class="ai-welcome-title">무엇이든 물어보세요!</div>'
                '<p class="ai-welcome-desc">'
                '2026-2027 프리미어리그의 경기 일정, 순위표, 최근 경기 결과·상세 리포트, '
                '득점·도움·세부 스탯 순위, 구단 감독·홈구장·부상자, 승부 예측, 선수 프로필을 '
                '실제 데이터를 바탕으로 답변해 드립니다.'
                '</p>'
                '<div class="ai-feature-row">'
                '<span class="ai-feature-chip">📅 경기 일정 · 결과 리포트</span>'
                '<span class="ai-feature-chip">📊 순위 · 득점 · 세부 스탯</span>'
                '<span class="ai-feature-chip">🏟️ 구단 · 감독 · 부상자 · 선수 프로필</span>'
                '</div>',
                unsafe_allow_html=True,
            )
            st.caption("위의 검색창에 질문을 입력하거나 추천 질문 버튼을 눌러 시작해 보세요.")
            return

        created_at = html.escape(str(result.get("created_at") or "-"))
        q_title = html.escape(str(result.get("question") or ""))
        st.markdown(
            f'<div class="ai-card-top">'
            f'<span class="ai-badge">TOUCHLINE AI</span>'
            f'<span class="ai-time">응답 시각 · {created_at}</span>'
            f'</div>'
            f'<div class="ai-q-title">{q_title}</div>',
            unsafe_allow_html=True,
        )
        st.markdown(clean_answer_markdown(result.get("answer", "")))

        source_labels = extract_source_labels(result.get("sources", []))
        if source_labels:
            chips = "".join(
                f'<span class="ai-source-chip">[{i}] {html.escape(lbl)}</span>'
                for i, lbl in enumerate(source_labels, 1)
            )
            st.markdown(
                f'<div class="ai-sources"><span class="ai-source-label">참고 출처</span>{chips}</div>',
                unsafe_allow_html=True,
            )


def render_history_panel(user_id: str | None):
    with st.container(border=True, key="ai_history_card"):
        if user_id:
            history_list, hist_err = get_history_api(user_id=user_id, limit=HISTORY_MAX_ITEMS)
        else:
            history_list, hist_err = st.session_state.ai_guest_history, None

        h_title_col, h_del_col = st.columns([2.2, 1], vertical_alignment="center")
        with h_title_col:
            cnt = min(len(history_list), HISTORY_MAX_ITEMS)
            st.markdown(
                f'<div class="ai-hist-head">'
                f'<span class="ai-hist-title">최근 질의응답 기록</span>'
                f'<span class="ai-hist-count">{cnt}/{HISTORY_MAX_ITEMS}</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
        with h_del_col:
            if history_list and not st.session_state.ai_confirm_clear:
                if st.button("전체 삭제", key="hist_clear_ask", use_container_width=True):
                    st.session_state.ai_confirm_clear = True
                    st.rerun()

        # 전체 삭제 확인 영역
        if st.session_state.ai_confirm_clear and history_list:
            st.warning("질문 기록을 모두 삭제할까요?")
            c_ok, c_cancel = st.columns(2)
            with c_ok:
                if st.button("삭제 확인", key="hist_clear_ok", type="primary", use_container_width=True):
                    if user_id:
                        ok, del_err = delete_history_api(user_id)
                        if not ok and del_err:
                            st.session_state.ai_error_msg = del_err
                    else:
                        st.session_state.ai_guest_history = []
                    st.session_state.ai_confirm_clear = False
                    st.session_state.ai_history_page = 1
                    st.rerun()
            with c_cancel:
                if st.button("취소", key="hist_clear_cancel", use_container_width=True):
                    st.session_state.ai_confirm_clear = False
                    st.rerun()

        if hist_err:
            st.caption(hist_err)
        elif not user_id:
            st.caption("로그인하시면 질문 기록이 계정에 자동 저장됩니다.")
        elif history_list:
            st.caption("질문을 클릭하면 왼쪽 카드에서 전체 답변을 확인할 수 있어요.")

        if not history_list:
            st.info("아직 질문 기록이 없어요.")
        else:
            items = history_list[:HISTORY_MAX_ITEMS]
            total_pages = (len(items) + HISTORY_PAGE_SIZE - 1) // HISTORY_PAGE_SIZE
            cur_page = max(1, min(st.session_state.ai_history_page, total_pages))
            st.session_state.ai_history_page = cur_page

            start_idx = (cur_page - 1) * HISTORY_PAGE_SIZE
            active_q = (st.session_state.ai_last_result or {}).get("question")
            for offset, item in enumerate(items[start_idx : start_idx + HISTORY_PAGE_SIZE]):
                q_text = item.get("question", "")
                a_text = item.get("answer", "")
                created_at = item.get("created_at") or ""
                title_short = q_text if len(q_text) <= 22 else q_text[:22] + "..."
                is_active = bool(active_q and active_q == q_text)

                if st.button(f"Q. {title_short}", key=f"open_hist_{start_idx + offset}", use_container_width=True):
                    st.session_state.ai_last_result = {
                        "question": q_text,
                        "team": None,
                        "intent": "AI_SEARCH",
                        "answer": a_text,
                        "sources": [],
                        "created_at": created_at,
                    }
                    st.rerun()
                meta_cls = "ai-hist-meta is-active" if is_active else "ai-hist-meta"
                summary_html = html.escape(extract_summary(a_text))
                time_html = html.escape(str(created_at))
                st.markdown(
                    f'<div class="{meta_cls}">{summary_html}<br>{time_html}</div>',
                    unsafe_allow_html=True,
                )

            if total_pages > 1:
                st.divider()
                p_prev, p_info, p_next = st.columns([1.2, 1, 1.2], vertical_alignment="center")
                with p_prev:
                    if st.button("◀ 이전", key="hist_prev", use_container_width=True, disabled=cur_page <= 1):
                        st.session_state.ai_history_page = cur_page - 1
                        st.rerun()
                with p_info:
                    st.markdown(
                        f'<div class="ai-page-num"><b>{cur_page}</b> / {total_pages}</div>',
                        unsafe_allow_html=True,
                    )
                with p_next:
                    if st.button("다음 ▶", key="hist_next", use_container_width=True, disabled=cur_page >= total_pages):
                        st.session_state.ai_history_page = cur_page + 1
                        st.rerun()

        st.markdown(
            '<div class="ai-notice-wrap">'
            '<div class="ai-notice-box">'
            '<b>기록 보관 안내</b><br>'
            '최근 9개까지 보관되며, 10번째 질문부터 오래된 기록이 자동 삭제됩니다.'
            '</div>'
            '</div>',
            unsafe_allow_html=True,
        )


# ----------------------------------------------------------------------
# 메인 페이지 실행 흐름
# ----------------------------------------------------------------------
init_session_state()

login_user = st.session_state.get("login_user")
user_id = login_user["user_id"] if isinstance(login_user, dict) else None
my_team_id = st.session_state.get("my_team_external_id")

st.markdown(
    '<div class="ai-hero">'
    '<div>'
    '<div class="ai-eyebrow">AI FOOTBALL INTELLIGENCE</div>'
    '<h1 class="ai-title">궁금한 축구, 더 깊게 알아보세요</h1>'
    '<p class="ai-subtitle">리그 소식부터 내 팀의 전력·일정·선수 기록까지, 실제 EPL 데이터를 근거로 답해드려요.</p>'
    '</div>'
    '<div class="ai-season-pill"><span class="ai-season-dot"></span>2026-2027 Premier League</div>'
    '</div>',
    unsafe_allow_html=True,
)

selected_team_name = render_team_selector(my_team_id)
render_search_bar(selected_team_name)
process_pending_search(selected_team_name, user_id)

if st.session_state.ai_error_msg:
    st.warning(st.session_state.ai_error_msg)

st.write("")

left_col, right_col = st.columns([2.3, 1], gap="medium")
with left_col:
    render_answer_card()
with right_col:
    render_history_panel(user_id)

st.divider()
st.caption("※ AI 답변은 부정확할 수 있습니다. 주요 정보는 원문과 공식 기록을 확인해 주세요.")
