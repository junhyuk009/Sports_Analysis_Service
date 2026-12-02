# 실시간 텍스트 중계 페이지
#  - 백엔드 스케줄러가 30초마다 Goal API 를 조회해 메모리 캐시에 저장
#  - 이 페이지는 15초마다 캐시만 다시 읽음 (st.fragment run_every)
from datetime import datetime

import streamlit as st
from common.header import show_header
from common.api import get_live_matches, get_live_match
from common.style import hide_sidebar

show_header() # 상단 바
hide_sidebar() # 사이드바 숨김

st.title("LIVE")

REFRESH_SECONDS = 15


def show_scoreboard(match):
    """점수판: 홈 - 경기시간 - 원정"""
    with st.container(border=True):
        home_col, mid_col, away_col = st.columns([4, 2, 4])

        with home_col:
            if match["home_team"]["image"]:
                st.image(match["home_team"]["image"], width=56)
            st.markdown(f"**{match['home_team']['name'] or '-'}**")

        with mid_col:
            home = match["home_score"] if match["home_score"] is not None else 0
            away = match["away_score"] if match["away_score"] is not None else 0
            st.markdown(f"<h2 style='text-align:center'>{home} : {away}</h2>", unsafe_allow_html=True)

            if match["is_finished"]:
                label = "종료"
            elif match["minute"]:
                label = match["minute"] if not str(match["minute"]).isdigit() else f"{match['minute']}'"
            else:
                label = match["status_label"]
            st.markdown(f"<p style='text-align:center'>🔴 {label}</p>" if not match["is_finished"]
                        else f"<p style='text-align:center'>{label}</p>", unsafe_allow_html=True)

        with away_col:
            if match["away_team"]["image"]:
                st.image(match["away_team"]["image"], width=56)
            st.markdown(f"**{match['away_team']['name'] or '-'}**")


@st.fragment(run_every=REFRESH_SECONDS)
def live_section():
    data, error = get_live_matches()

    if error:
        st.error(error)
        return

    matches = data["matches"]

    # 진행 중인 경기가 없을 때 → 다음 경기 안내
    if not matches:
        st.info("지금 진행 중인 EPL 경기가 없습니다.")
        next_match = data.get("next_match")
        if next_match:
            kickoff = datetime.fromisoformat(next_match["kickoff"])
            st.markdown(
                f"**다음 경기** · {kickoff.strftime('%m월 %d일 %H:%M')}  \n"
                f"{next_match['home_team']['name']} vs {next_match['away_team']['name']}"
            )
        if data.get("last_error"):
            st.caption(f"최근 오류: {data['last_error']}")
        return

    # 경기 선택 (여러 경기가 동시에 진행될 때)
    labels = {
        m["match_id"]: f"{m['home_team']['name']} {m['home_score'] if m['home_score'] is not None else 0}"
                       f" : {m['away_score'] if m['away_score'] is not None else 0} {m['away_team']['name']}"
                       + (" (종료)" if m["is_finished"] else "")
        for m in matches
    }
    match_ids = list(labels.keys())

    if st.session_state.get("live_match_id") not in match_ids:
        st.session_state.live_match_id = match_ids[0]

    if len(match_ids) > 1:
        st.radio(
            "경기 선택",
            options=match_ids,
            format_func=lambda match_id: labels[match_id],
            key="live_match_id",
            horizontal=True,
            label_visibility="collapsed",
        )

    detail, error = get_live_match(st.session_state.live_match_id)
    if error:
        st.warning(error)
        return

    show_scoreboard(detail)

    log_tab, text_tab = st.tabs(["이벤트 로그", "텍스트 중계"])

    with log_tab:
        if not detail["timeline"]:
            st.caption("아직 골/카드/교체 기록이 없습니다.")
        for item in detail["timeline"]:
            minute_col, home_col, away_col = st.columns([1, 4, 4])
            minute_col.write(item["minute"])
            if item["team"] == "HOME":
                home_col.write(item["text"])
            else:
                away_col.write(item["text"])

    with text_tab:
        if not detail["commentary"]:
            st.caption("텍스트 중계가 아직 없습니다.")
        for comment in detail["commentary"]:
            st.markdown(f"`{comment['minute'] or '-'}` {comment['text']}")

    updated = detail["updated_at"][11:19]
    st.caption(f"마지막 갱신 {updated} · {REFRESH_SECONDS}초마다 자동 새로고침")


live_section()
