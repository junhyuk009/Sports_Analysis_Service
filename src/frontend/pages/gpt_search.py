# AI 검색 페이지
# - 백엔드 API 연동: POST /ai/ask, GET /ai/history
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests
import streamlit as st
from common.api import API_BASE_URL
from common.header import show_header
from common.style import hide_sidebar
from src.backend.database.db import select_teams

show_header()  # 상단 바
hide_sidebar()  # 사이드바 숨김

MAX_QUESTION_LEN = 200
SESSION_DEFAULTS = {
    "ai_question_input": "",
    "ai_pending_question": None,
    "ai_pending_meta": None,
    "ai_future": None,
    "ai_loading": False,
    "ai_last_result": None,
    "ai_error_msg": None,
    "ai_guest_history": [],
}


# DB / API 헬퍼 함수
@st.cache_data(ttl=3600)
# DB teams 테이블에서 EPL 팀 목록 조회
def get_teams():
    try:
        return select_teams()
    except Exception:
        return []


# POST /ai/ask 호출
def ask_ai_api(question: str, team: str | None = None, user_id: str | None = None):
    payload = {
        "question": question,
        "team": team,
        "user_id": user_id,
    }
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
def get_history_api(user_id: str, limit: int = 10):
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

    data = res.json()
    return data.get("history", []), None


# 선택 팀에 맞춰 추천 질문 3개 생성
def get_recommended_questions(team_name: str | None) -> list[str]:
    if team_name:
        return [
            f"{team_name} 다음 경기 일정 알려줘",
            f"{team_name} 최근 경기 결과와 현재 순위는?",
            f"{team_name} 감독과 현재 부상자 명단은?",
        ]
    return [
        "이번 주 빅매치는?",
        "이번 시즌 득점·도움 순위 알려줘",
        "현재 우승 경쟁 상황은?",
    ]


# 응답 sources에서 사람이 읽기 좋은 근거 출처 라벨 추출
def extract_source_labels(sources: list) -> list[str]:
    if not sources:
        return []
    labels = []
    for src in sources:
        if not isinstance(src, dict):
            continue
        if "standings" in src:
            labels.append("Goal API 실시간 순위표")
        if "fixtures" in src or "season_matches" in src:
            labels.append("Goal API 경기 일정")
        if "recent_results" in src or "matches_in_requested_period" in src:
            labels.append("Goal API 경기 결과")
        if "rankings" in src:
            labels.append(f"Goal API {src.get('ranking_type', '선수 스탯 순위')}")
        if "goals_ranking" in src or "assists_ranking" in src:
            labels.append("Goal API 득점·도움 순위")
        if "coach" in src or "stadium" in src or "injured_by_team" in src:
            labels.append("Goal API 구단·부상자 데이터")
        if "goals_events" in src or "team_statistics" in src:
            labels.append("Goal API 경기 상세 리포트")
        if "live_matches" in src:
            labels.append("Goal API 실시간 라이브")
        if "analysis_type" in src:
            labels.append("Goal API 전력·최근 폼 종합 데이터")
        if "players" in src or "club" in src or "club_profile" in src or "ranking" in src:
            labels.append("EPL 선수 DB (epl_players.csv)")
    # 중복 제거 (순서 유지)
    return list(dict.fromkeys(labels)) or ["2026-2027 EPL 실데이터"]


# AI 요청 중복 실행 방지용
@st.cache_resource
def _get_executor() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(max_workers=2)


# 추천 질문 클릭시 바로 검색하지 않고 입력칸에만 채워넣기
def _trigger_recommended(question_text: str):
    if st.session_state.get("ai_loading") or st.session_state.get("ai_future") is not None:
        return
    st.session_state.ai_question_input = question_text
    st.session_state.ai_error_msg = None


# 세션 상태 초기화
for key, default_val in SESSION_DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = list(default_val) if isinstance(default_val, list) else default_val

login_user = st.session_state.get("login_user")
user_id = login_user["user_id"] if isinstance(login_user, dict) else None
my_team_id = st.session_state.get("my_team_external_id")


# 제목 영역
st.caption("AI FOOTBALL INTELLIGENCE · Premier League (2026-2027)")
st.title("궁금한 축구, 더 깊게 알아보세요")
st.caption("리그 소식부터 내 팀의 전력·일정·선수 기록까지, 실제 EPL 데이터를 근거로 답해드려요.")


# 팀 선택 (EPL 고정, 회원은 마이팀 기본 선택)
teams = get_teams()
team_names = {t["team_id"]: (t["team_name_ko"] or t["team_name_en"]) for t in teams}
team_options = [None] + list(team_names.keys())

# 로그인 회원의 마이팀이 바뀌었거나 최초 진입 시 기본값 반영
if (
    "ai_selected_team_id" not in st.session_state
    or st.session_state.get("ai_last_my_team_id") != my_team_id
):
    st.session_state.ai_last_my_team_id = my_team_id
    st.session_state.ai_selected_team_id = my_team_id if my_team_id in team_options else None

sel_col, _ = st.columns([2, 5])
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


# 질문 입력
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


# 추천 질문 3개 (선택 팀에 맞춰 문구 변경, 좌측 정렬)
rec_questions = get_recommended_questions(selected_team_name)
r_label_col, r_col1, r_col2, r_col3, _ = st.columns(
    [0.55, 1.5, 1.85, 1.75, 2.85],
    vertical_alignment="center",
)
with r_label_col:
    st.caption("추천 질문")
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


# 질문 실행 처리
if st.session_state.ai_pending_question and st.session_state.ai_future is None:
    pending_q = st.session_state.ai_pending_question
    st.session_state.ai_pending_question = None
    st.session_state.ai_loading = True
    st.session_state.ai_pending_meta = {
        "question": pending_q,
        "team": selected_team_name,
    }
    st.session_state.ai_future = _get_executor().submit(
        ask_ai_api,
        pending_q,
        selected_team_name,
        user_id,
    )
    st.rerun()

if st.session_state.ai_future is not None:
    future = st.session_state.ai_future
    with st.spinner("TOUCHLINE AI가 2026-2027 EPL 실데이터를 조회·분석 중입니다..."):
        data, err = future.result()

    meta = st.session_state.ai_pending_meta or {}
    asked_q = meta.get("question", "")
    asked_team = meta.get("team")

    st.session_state.ai_future = None
    st.session_state.ai_pending_meta = None
    st.session_state.ai_loading = False

    if err:
        st.session_state.ai_error_msg = err
    elif data:
        st.session_state.ai_error_msg = None
        result_item = {
            "question": asked_q,
            "team": asked_team,
            "intent": data.get("intent", "AI_SEARCH"),
            "answer": data.get("answer", ""),
            "sources": data.get("sources") or [],
            "created_at": data.get("created_at") or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        st.session_state.ai_last_result = result_item

        # 비회원인 경우 현재 세션에 최근 10건 보관 (동일 질문은 최신 1건으로)
        if not user_id:
            q_norm = " ".join(asked_q.strip().split())
            st.session_state.ai_guest_history = [
                h for h in st.session_state.ai_guest_history
                if " ".join(str(h.get("question", "")).strip().split()) != q_norm
            ]
            st.session_state.ai_guest_history.insert(0, result_item)
            st.session_state.ai_guest_history = st.session_state.ai_guest_history[:10]

    st.rerun()

if st.session_state.ai_error_msg:
    st.warning(st.session_state.ai_error_msg)

st.write("")


# 메인 2단 레이아웃: 좌측 AI 답변 카드 / 우측 최근 질의응답 기록
left_col, right_col = st.columns([1.65, 1], gap="large")

# AI 답변 카드
with left_col:
    with st.container(border=True):
        result = st.session_state.ai_last_result

        if not result:
            st.markdown("#### `TOUCHLINE AI`")
            st.subheader("무엇이든 물어보세요!")
            st.write(
                "2026-2027 프리미어리그의 경기 일정, 순위표, 최근 경기 결과·상세 리포트, "
                "득점·도움·세부 스탯 순위, 구단 감독·홈구장·부상자, 승부 예측, 선수 프로필을 "
                "실제 데이터를 바탕으로 답변해 드립니다."
            )
            st.caption("위의 검색창에 질문을 입력하거나 추천 질문 버튼을 눌러 시작해 보세요.")
        else:
            st.markdown("#### `TOUCHLINE AI`")
            st.subheader(result.get("question", ""))
            st.caption(f"응답 시각: {result.get('created_at', '-')}")
            st.markdown(
                "<hr style='margin: 4px 0 14px 0; border: none; border-top: 1px solid rgba(250, 250, 250, 0.2);'>",
                unsafe_allow_html=True,
            )
            st.markdown(result.get("answer", ""))

            source_labels = extract_source_labels(result.get("sources", []))
            if source_labels:
                st.divider()
                st.caption("참고 출처: " + " · ".join(f"[{i}] {lbl}" for i, lbl in enumerate(source_labels, 1)))
                with st.expander("참고 데이터 원문 보기"):
                    st.json(result.get("sources", []))


# 최근 질의응답 기록 (최대 10개 / 비회원은 세션 기록)
with right_col:
    with st.container(border=True):
        st.subheader("최근 질의응답 기록")

        if user_id:
            history_list, hist_err = get_history_api(user_id=user_id, limit=10)
            if hist_err:
                st.caption(hist_err)
        else:
            st.caption("로그인하시면 질문 기록이 계정에 자동 저장됩니다.")
            history_list = st.session_state.ai_guest_history

        if not history_list:
            st.info("아직 질문 기록이 없어요.")
        else:
            for idx, item in enumerate(history_list[:10]):
                q_text = item.get("question", "")
                a_text = item.get("answer", "")
                created_at = item.get("created_at") or ""
                preview = a_text.replace("\n", " ").strip()
                if len(preview) > 55:
                    preview = preview[:55] + "..."

                title_short = q_text if len(q_text) <= 28 else q_text[:28] + "..."
                with st.expander(f"Q. {title_short}", expanded=False):
                    if created_at:
                        st.caption(f"질문 일시: {created_at}")
                    st.markdown(f"**질문:** {q_text}")
                    st.markdown(a_text)
                    if st.button("왼쪽 카드에서 크게 보기", key=f"open_hist_{idx}", use_container_width=True):
                        st.session_state.ai_last_result = {
                            "question": q_text,
                            "team": None,
                            "intent": "AI_SEARCH",
                            "answer": a_text,
                            "sources": [],
                            "created_at": created_at,
                        }
                        st.rerun()

                st.caption(f"{preview}  \n{created_at}")


# 하단 안내 문구
st.divider()
st.caption("※ AI 답변은 부정확할 수 있습니다. 주요 정보는 원문과 공식 기록을 확인해 주세요.")
