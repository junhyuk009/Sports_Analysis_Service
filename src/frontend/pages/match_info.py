# import html
# import requests
# import streamlit as st
# from common.api import API_BASE_URL
# from common.header import show_header
# from common.style import hide_sidebar
#
# show_header()
# hide_sidebar()
#
# st.title('Sports Match Info')
#
# STAT_ITEMS = [
#     ("Ball Possession", "볼점유율", True),
#     ("Shots Total", "슈팅", False),
#     ("Shots On Goal", "유효슈팅", False),
#     ("Passes Total", "패스시도", False),
#     ("Passes Accurate", "패스성공", False),
#     ("Dangerous Attacks", "위험한 공격", False),
#     ("Corners", "코너킥", False),
#     ("Free Kick", "프리킥", False),
#     ("Offsides", "오프사이드", False),
#     ("Saves", "선방", False),
#     ("Goal Kick", "골킥", False),
#     ("Substitution", "선수교체", False),
#     ("Fouls", "파울", False),
#     ("Yellow Cards", "경고", False),
#     ("Red Cards", "퇴장", False),
# ]
#
#
# def _to_num(val) -> float:
#     try:
#         return float(str(val).replace("%", "").strip())
#     except (TypeError, ValueError):
#         return 0.0
#
#
# @st.cache_data(ttl=300, show_spinner="경기 상세 기록을 불러오는 중...")
# def fetch_match_detail(match_id: str):
#     try:
#         res = requests.get(f"{API_BASE_URL}/api/v1/matches/{match_id}/detail", timeout=15)
#         if res.status_code >= 400:
#             return None, f"데이터를 불러오지 못했습니다. ({res.status_code})"
#         return res.json(), None
#     except requests.RequestException:
#         return None, "백엔드 서버에 연결할 수 없습니다."
#
#
# # league.py 선택된 매치
# match = st.session_state.get("selected_match")
#
# top_l, top_r = st.columns([5, 1])
# with top_l:
#     st.title("경기 상세 기록")
# with top_r:
#     if st.button("← 일정으로", use_container_width=True):
#         st.switch_page("pages/league.py")
#
# if not match:
#     st.info("리그 일정 화면에서 종료된 경기를 선택해 주세요.")
#     st.stop()
#
# home = match["home_team"]
# away = match["away_team"]
# match_id = match["match_id"]


import streamlit as st

from common.header import show_header
from common.api import call_api
from common.style import hide_sidebar


show_header()
hide_sidebar()

st.title("Match Information")


def show_match_info():
    match_id = st.session_state.get("selected_match_id")

    with st.container(border=True):

        if not match_id:
            st.warning("선택된 경기 정보가 없습니다.")
            if st.button("경기일정으로 돌아가기"):
                st.switch_page("pages/league.py")
            return

        data, error = call_api(
            f"/api/v1/fixtures/{match_id}/detail"
        )

        if error:
            st.error(error)
            return

        detail = data.get("detail", {})
        statistics = data.get("statistics", {})

        home_name = detail.get("homeTeamName", "홈팀")
        away_name = detail.get("awayTeamName", "원정팀")

        home_score = detail.get("homeTeamScore", "-")
        away_score = detail.get("awayTeamScore", "-")

        match_date = detail.get("matchDate", "")
        # match_time = detail.get("matchTime", "")
        match_status = detail.get("matchStatus", "")

        st.subheader(f"{home_name} vs {away_name}")

        st.caption(
            f"{(match_date)}| {match_status}"
        )

        home_col, score_col, away_col = st.columns([2, 1, 2])

        with home_col:
            st.markdown(f"### {home_name}")

        with score_col:
            st.markdown(
                f"## {home_score} : {away_score}"
            )

        with away_col:
            st.markdown(f"### {away_name}")

        st.divider()

        if statistics:
            full_time = statistics.get("match", {}).get("fullTime", [])

            if full_time:
                st.subheader("경기 통계")

                stat_names = {
                    "Ball Possession": "볼 점유율",
                    "Shots Total": "슈팅",
                    "On Target": "유효슈팅",
                    "Passes Total": "패스시도",
                    "Passes Accurate": "패스성공",
                    "Corners": "코너킥",
                    "Free Kick": "프리킥",
                    "Penalty": "페널티킥",
                    "Offsides": "오프사이드",
                    "Saves": "선방",
                    "Goal Kick": "골킥",
                    "Substitution": "선수 교체",
                    "Fouls": "파울",
                    "Yellow Cards": "경고"
                }

                stat_rows = []

                for stat_type, stat_name in stat_names.items():
                    for item in reversed(full_time):
                        if item.get("type") == stat_type:
                            home_value = item.get("home", "0")
                            away_value = item.get("away", "0")

                            home_num = float(home_value.replace("%", ""))
                            away_num = float(away_value.replace("%", ""))

                            max_value = max(home_num, away_num, 1)

                            stat_rows.append({
                                "name": stat_name,
                                "home": home_value,
                                "away": away_value,
                                "home_width": home_num / max_value * 100,
                                "away_width": away_num / max_value * 100
                            })
                            break

                st.dataframe(
                    stat_rows,
                    hide_index=True,
                    use_container_width=True
                )
            else:
                st.info("경기 통계 정보가 없습니다.")
        else:
            st.info("경기 통계 정보가 없습니다.")

        if st.button("경기일정으로 돌아가기"):
            st.switch_page("pages/league.py")


show_match_info()