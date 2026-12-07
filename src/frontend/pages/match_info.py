import html
import streamlit as st

from common.header import show_header
from common.api import call_api
from common.style import hide_sidebar
from src.backend.database.db import select_teams


show_header()
hide_sidebar()

st.set_page_config(
    page_title="축구 승부 예측 서비스",
    page_icon="⚽",
    layout="wide"
)

st.title("Match Information")


@st.cache_data(ttl=3600)
def get_teams_by_id() -> dict:
    try:
        return {str(t["team_id"]): t for t in select_teams()}
    except Exception:
        return {}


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

        teams_map = get_teams_by_id()
        home_id = str(detail.get("homeTeamId") or "")
        away_id = str(detail.get("awayTeamId") or "")
        home_db = teams_map.get(home_id, {})
        away_db = teams_map.get(away_id, {})

        home_name = home_db.get("team_name_ko") or detail.get("homeTeamName", "홈팀")
        away_name = away_db.get("team_name_ko") or detail.get("awayTeamName", "원정팀")
        home_logo = (
            detail.get("teamHomeBadge")
            or (detail.get("homeTeam") or {}).get("badge")
            or home_db.get("image")
            or ""
        )
        away_logo = (
            detail.get("teamAwayBadge")
            or (detail.get("awayTeam") or {}).get("badge")
            or away_db.get("image")
            or ""
        )

        home_score = detail.get("homeTeamScore", "-")
        away_score = detail.get("awayTeamScore", "-")

        match_date = detail.get("matchDate", "")
        match_status = detail.get("matchStatus", "")

        st.caption(f"{match_date} | {match_status}")

        home_col, score_col, away_col = st.columns([2, 1, 2], vertical_alignment="center")

        with home_col:
            home_img = (
                f'<img src="{html.escape(home_logo, quote=True)}" '
                'style="width:64px; height:64px; object-fit:contain; margin-bottom:8px;">'
                if home_logo
                else ""
            )
            st.markdown(
                f"<div style='text-align:center;'>{home_img}"
                f"<div style='font-size:20px; font-weight:700;'>{html.escape(home_name)}</div>"
                f"<div style='font-size:12px; color:#9aa4b2;'>HOME</div></div>",
                unsafe_allow_html=True,
            )

        with score_col:
            st.markdown(
                f"<div style='text-align:center; font-size:36px; font-weight:800;'>{home_score} : {away_score}</div>",
                unsafe_allow_html=True,
            )

        with away_col:
            away_img = (
                f'<img src="{html.escape(away_logo, quote=True)}" '
                'style="width:64px; height:64px; object-fit:contain; margin-bottom:8px;">'
                if away_logo
                else ""
            )
            st.markdown(
                f"<div style='text-align:center;'>{away_img}"
                f"<div style='font-size:20px; font-weight:700;'>{html.escape(away_name)}</div>"
                f"<div style='font-size:12px; color:#9aa4b2;'>AWAY</div></div>",
                unsafe_allow_html=True,
            )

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