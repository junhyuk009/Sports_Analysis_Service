import streamlit as st
import html

from pathlib import Path
from common.header import show_header
from common.style import hide_sidebar
from common.myteam_data import (
    get_teams,
    get_user_team,
    update_user_team,
    get_team_cheer_info,
    get_team_info,
    get_team_standing,
    get_recent_five_results,
    get_live_matches,
    get_league_standings,
    get_upcoming_fixtures
)


show_header()
hide_sidebar()

# CSS 파일 적용
CSS_PATH = (
    Path(__file__).resolve().parents[1]
    / "styles"
    / "my_team.css"
)

if CSS_PATH.exists():
    with open(CSS_PATH, "r", encoding="utf-8") as file:
        css = file.read()

    st.markdown(
        f"<style>{css}</style>",
        unsafe_allow_html=True
    )
else:
    st.warning(f"CSS 파일을 찾을 수 없습니다: {CSS_PATH}")

st.set_page_config(
    page_title="축구 승부 예측 서비스",
    page_icon="⚽",
    layout="wide"
)

nickname = st.session_state.get("nickname")

# 로그인 상태 확인
login_user = st.session_state.get("login_user")
is_guest = st.session_state.get("guest", False)


# MY TEAM 세션 초기화
if "my_team_external_id" not in st.session_state:
    st.session_state.my_team_external_id = None

# 팀 변경 모드 초기화
if "change_my_team" not in st.session_state:
    st.session_state.change_my_team = False


# 경기 카드 표시
def show_match(match):
    with st.container(border=True):
        st.caption(
            f"{match['date']}  {match['time']}  ·  "
            f"{match.get('status_label', '예정')}"
        )

        home_team = match.get("home_team", {})
        away_team = match.get("away_team", {})

        home_image = html.escape(
            home_team.get("image") or "",
            quote=True
        )
        away_image = html.escape(
            away_team.get("image") or "",
            quote=True
        )

        home_name = html.escape(
            home_team.get("name") or "정보 없음"
        )
        away_name = html.escape(
            away_team.get("name") or "정보 없음"
        )

        home_html = f"""
        <div style="text-align:center;">
            <img src="{home_image}"
                 style="width:45px; height:45px; object-fit:contain;">
            <div style="white-space:nowrap; margin-top:5px;">
                {home_name}
                <span style="color:#A0A0A0; font-size:10px; margin-left:4px;">
                    HOME
                </span>
            </div>
        </div>
        """

        away_html = f"""
        <div style="text-align:center;">
            <img src="{away_image}"
                 style="width:45px; height:45px; object-fit:contain;">
            <div style="white-space:nowrap; margin-top:5px;">
                {away_name}
                <span style="color:#A0A0A0; font-size:10px; margin-left:4px;">
                    AWAY
                </span>
            </div>
        </div>
        """

        home_col, vs_col, away_col = st.columns([1, 0.5, 1])

        with home_col:
            st.markdown(home_html, unsafe_allow_html=True)

        with vs_col:
            st.markdown(
                "<div style='text-align:center; padding-top:12px;'>"
                "<b>VS</b></div>",
                unsafe_allow_html=True
            )

        with away_col:
            st.markdown(away_html, unsafe_allow_html=True)


# 팀 선택 화면
def show_team_select(user_id, my_team_id):
    with st.container(border=True):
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

            select_col, cancel_col = st.columns(2)

            # 팀 선택 완료
            with select_col:
                if st.button(
                    "팀 선택 완료",
                    use_container_width=True
                ):
                    if selected_team_name_ko is None:
                        st.warning("팀을 선택해주세요.")
                    else:
                        selected_team_id = team_options[
                            selected_team_name_ko
                        ]

                        # DB에 팀 ID 저장
                        update_user_team(
                            selected_team_id,
                            user_id
                        )

                        # 세션에도 팀 ID 저장
                        st.session_state.my_team_external_id = (
                            selected_team_id
                        )

                        # DB에서 최신 팀 정보 다시 조회하도록 초기화
                        st.session_state.my_team_loaded_user_id = None

                        # 팀 변경 모드 종료
                        st.session_state.change_my_team = False

                        st.rerun()

            # 기존 팀이 있는 경우 취소 버튼 표시
            if my_team_id is not None:
                with cancel_col:
                    if st.button(
                        "취소",
                        use_container_width=True
                    ):
                        st.session_state.change_my_team = False
                        st.rerun()

        else:
            st.error("팀 목록을 불러오지 못했습니다.")


# 팀 기본 정보 표시
def show_team_info(team_info, team_id):
    cheer_info = get_team_cheer_info(team_id)

    primary_color = "#FFFFFF"

    if cheer_info:
        primary_color = str(cheer_info[3] or "#FFFFFF")

        if (
            len(primary_color) != 7
            or not primary_color.startswith("#")
            or any(
                char not in "0123456789abcdefABCDEF"
                for char in primary_color[1:]
            )
        ):
            primary_color = "#FFFFFF"

    with st.container(
        border=True,
        key="my-club-card"
    ):
        # 팀 고유 색상을 CSS 변수로 전달
        st.markdown(
            f"""
            <style>
            .st-key-my-club-card {{
                --team-primary-color: {primary_color};
            }}
            </style>
            """,
            unsafe_allow_html=True
        )

        st.markdown(
            '<div class="my-club-title">MY CLUB / PREMIER LEAGUE</div>',
            unsafe_allow_html=True
        )

        info_col, cheer_col, detail_col = st.columns([1, 5, 1])

        with info_col:
            if team_info.get("badge"):
                st.image(team_info["badge"], width=180)
            else:
                st.write("팀 엠블럼 정보가 없습니다.")

            st.write(
                st.session_state.my_team_name_ko,
                "·",
                team_info["name"]
            )

        with cheer_col:
            if cheer_info:
                cheer_message = html.escape(str(cheer_info[2]))

                st.markdown(
                    f"""
                    <div class="team-cheer-message"
                         style="color:{primary_color};">
                        {cheer_message}
                    </div>
                    """,
                    unsafe_allow_html=True
                )
            else:
                st.write("응원 문구 정보가 없습니다.")

        with detail_col:
            st.markdown(
                f'<div class="team-founded">{team_info.get("founded", "정보 없음")}</div>',
                unsafe_allow_html=True
            )

            st.write(
                f"{team_info.get('venueCity', '정보 없음')}"
            )

            st.write(
                f"{team_info.get('venueName', '정보 없음')}"
            )


# 팀 시즌 성적 표시
def show_team_standing(team_id):
    st.subheader("팀 시즌 성적")

    team_standing = get_team_standing(team_id)

    if not team_standing:
        st.warning("팀 시즌 성적을 불러오지 못했습니다.")
        return

    rank_col, points_col, recent_col = st.columns(3)

    with rank_col:
        with st.container(border=True, key="standing-rank-card"):
            st.metric(
                "리그 순위",
                f"{team_standing['position']}위"
                if team_standing["position"] is not None
                else "정보 없음"
            )

    with points_col:
        with st.container(border=True, key="standing-points-card"):
            st.metric(
                "승점",
                team_standing["points"]
                if team_standing["points"] is not None
                else "정보 없음"
            )

            st.text(
                f"{team_standing['played']}경기  "
                f"{team_standing['won']}승"
                f"{team_standing['draw']}무"
                f"{team_standing['lost']}패"
            )

    with recent_col:
        with st.container(border=True, key="standing-recent-card"):
            recent_results = get_recent_five_results(team_id)

            st.write("최근 5경기")

            if recent_results and recent_results["count"] > 0:
                result_cols = st.columns(5)

                for i, result in enumerate(
                    recent_results["results"]
                ):
                    with result_cols[i]:
                        if result == "W":
                            st.success("W")
                        elif result == "D":
                            st.warning("D")
                        else:
                            st.error("L")

                points = recent_results["points"]

                if points >= 10:
                    st.success("훌륭한 경기력입니다!")
                elif points >= 6:
                    st.info("준수한 성적입니다.")
                else:
                    st.warning("아쉬운 성적입니다.")

            else:
                st.write("최근 경기 결과가 없습니다.")


# 다가오는 경기 표시
def show_upcoming_matches(team_id):
    with st.container(border=True, key="schedule-card"):
        st.subheader("경기 일정")

        upcoming_matches = get_upcoming_fixtures(team_id)

        if upcoming_matches is None:
            st.warning("경기 정보를 불러오지 못했습니다.")

        elif not upcoming_matches:
            st.info("예정된 경기가 없습니다.")

        else:
            # 기본 화면에는 최대 3경기 표시
            visible_matches = upcoming_matches[:3]

            for match in visible_matches:
                show_match(match)

            # 4경기 이상이면 나머지 경기 펼쳐보기
            if len(upcoming_matches) > 3:
                remaining_count = len(upcoming_matches) - 3

                with st.expander(
                    f"전체 경기 보기 (추가 {remaining_count}경기)"
                ):
                    for match in upcoming_matches[3:]:
                        show_match(match)

            st.caption(
                f"향후 30일간 예정 경기: 총 {len(upcoming_matches)}경기"
            )


# EPL 실시간 경기 표시
def show_live_matches():
    with st.container(border=True, key="live-matches-card"):
        st.subheader("실시간 경기")

        live_matches = get_live_matches()

        if live_matches is None:
            st.warning("실시간 경기 정보를 불러오지 못했습니다.")

        elif not live_matches:
            st.info("현재 진행 중인 경기가 없습니다.")

        else:
            for match in live_matches:
                with st.container(border=True, key=f"live-match-{match.get('id', match.get('homeTeam', 'unknown'))}"):
                    minute = match.get("minute")

                    if minute is not None:
                        st.caption(f"🔴 LIVE · {minute}'")
                    else:
                        st.caption("🔴 LIVE")

                    home_col, score_col, away_col = st.columns(
                        [1, 0.7, 1]
                    )

                    with home_col:
                        st.markdown(
                            f"**{match.get('homeTeam') or '정보 없음'}**"
                        )

                    with score_col:
                        home_score = match.get("homeScore")
                        away_score = match.get("awayScore")

                        if (
                            home_score is not None
                            and away_score is not None
                        ):
                            st.markdown(
                                f"### {home_score} : {away_score}"
                            )
                        else:
                            st.markdown("### - : -")

                    with away_col:
                        st.markdown(
                            f"**{match.get('awayTeam') or '정보 없음'}**"
                        )

        if st.button(
            "실시간 텍스트 중계 보기 →",
            key="go_live_page",
            use_container_width=True
        ):
            st.switch_page("pages/live.py")



# EPL 전체 순위 표시
def show_league_table(team_id):
    with st.container(border=True, key="league-table-card"):
        title_col, button_col = st.columns([2, 1.5])

        with title_col:
            st.subheader("리그 순위")

        with button_col:
            if st.button(
                "전체 순위 →",
                key="go_league",
                use_container_width=True
            ):
                st.switch_page("pages/league.py")

        standings = get_league_standings(team_id)

        if standings is None:
            st.warning("리그 순위를 불러오지 못했습니다.")

        elif not standings:
            st.info("리그 순위 정보가 없습니다.")

        else:
            table_html = """
            <style>
            .league-table {
                width: 100%;
                border-collapse: collapse;
                font-size: 13px;
            }

            .league-table th {
                color: #999999;
                font-size: 11px;
                font-weight: normal;
                padding: 8px 4px;
                border-bottom: 1px solid #555555;
                text-align: center;
            }

            .league-table td {
                padding: 9px 4px;
                border-bottom: 1px solid #333333;
                text-align: center;
            }

            .league-table .team-name {
                text-align: left;
                padding-left: 8px;
            }

            .league-table .my-team {
                background-color: rgba(50, 130, 130, 0.20);
                font-weight: bold;
            }

            .league-table .my-team td:first-child {
                border-left: 3px solid #3282dc;
            }
            </style>

            <table class="league-table">
                <thead>
                    <tr>
                        <th>순위</th>
                        <th style="text-align:left;">팀 이름</th>
                        <th>승점</th>
                    </tr>
                </thead>
                <tbody>
            """

            for row in standings:
                position = row.get("position")
                points = row.get("points")
                team = row.get("team") or {}

                team_name = html.escape(
                    str(team.get("name") or "정보 없음")
                )

                my_team_class = (
                    "my-team"
                    if row.get("is_my_team")
                    else ""
                )

                table_html += f"""
                    <tr class="{my_team_class}">
                        <td>{position if position is not None else "-"}</td>
                        <td class="team-name">{team_name}</td>
                        <td>{points if points is not None else "-"}</td>
                    </tr>
                """

            table_html += """
                </tbody>
            </table>
            """

            st.html(table_html)


# 게스트 화면
if is_guest or not login_user:
        st.title("MY TEAM")
        st.warning("MY TEAM은 로그인 이후에 사용가능합니다")

        if st.button(
            "로그인 화면으로 이동",
            use_container_width=True
        ):
            st.session_state.guest = False
            st.switch_page("app.py")


# 일반 로그인 사용자 화면
else:
    user_id = login_user["user_id"]

    # DB에 저장된 응원팀 정보 불러오기
    # 다른 계정으로 로그인하면 해당 계정의 팀 정보 새로 조회
    if st.session_state.get("my_team_loaded_user_id") != user_id:
        user_team = get_user_team(user_id)

        if user_team:
            st.session_state.my_team_external_id = user_team[0]
            st.session_state.my_team_name_en = user_team[1]
            st.session_state.my_team_name_ko = user_team[2]

        else:
            st.session_state.my_team_external_id = None
            st.session_state.my_team_name_en = None
            st.session_state.my_team_name_ko = None

        # 조회한 사용자 ID 저장
        st.session_state.my_team_loaded_user_id = user_id

    my_team_id = st.session_state.my_team_external_id

    # 페이지 제목 및 팀 변경 버튼
    title_col, change_col = st.columns([0.8, 0.2])

    with title_col:
        st.markdown(
            '<div class="my-team-title">MY TEAM</div>',
            unsafe_allow_html=True
        )
        st.subheader("내 팀 응원하기")
        st.caption(
            f"{nickname}님, 오늘도 응원팀과 함께 뜨겁게."
        )

    with change_col:
        if my_team_id and not st.session_state.change_my_team:
            if st.button(
                "MY TEAM 변경",
                use_container_width=True
            ):
                st.session_state.change_my_team = True
                st.rerun()

    # 팀 미선택 또는 팀 변경 상태
    if my_team_id is None or st.session_state.change_my_team:
        show_team_select(user_id, my_team_id)

    # 팀을 이미 선택한 경우
    else:
        team_id = my_team_id
        team_info = get_team_info(team_id)

        if team_info:
            left_col, right_col = st.columns([8, 2])

            with left_col:
                show_team_info(team_info, team_id)
                show_team_standing(team_id)
                show_upcoming_matches(team_id)

            with right_col:
                show_live_matches()
                show_league_table(team_id)

        else:
            with st.container(border=True):
                st.warning("선택한 팀 정보를 찾을 수 없습니다.")