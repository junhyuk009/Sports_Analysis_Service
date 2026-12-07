import html
import re
import unicodedata
import streamlit as st
from pathlib import Path

from common.header import show_header
from common.api import call_api
from common.style import hide_sidebar
from src.backend.database.db import select_teams, select_players_for_ranking


st.set_page_config(
    page_title="축구 승부 예측 서비스",
    page_icon="⚽",
    layout="wide"
)

show_header()
hide_sidebar()

title_col, button_col = st.columns([7, 1])
with title_col:
    st.title("Match Information")
with button_col:
    if st.button(
        "경기일정으로 돌아가기",
        icon=":material/arrow_back:",
        use_container_width=True
    ):
        st.session_state["league_view"] = "일정"
        st.switch_page("pages/league.py")


# CSS 파일을 불러와 경기 통계 그래프에 적용
CSS_PATH = (
    Path(__file__).resolve().parents[1]
    / "styles"
    / "match_info_graph.css"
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


# DB에서 팀 정보를 조회하고 팀 ID를 기준으로 정리
@st.cache_data(ttl=3600)
def get_teams_by_id() -> dict:
    try:
        return {
            str(team["team_id"]): team
            for team in select_teams()
        }
    except Exception:
        return {}


def _norm_player_name(name) -> str:
    s = unicodedata.normalize("NFKD", str(name or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9\s]", " ", s.lower()).strip()


def _minute_sort_key(minute) -> float:
    text = str(minute or "").replace("'", "").strip()
    if "+" in text:
        base, extra = text.split("+", 1)
        try:
            return int(base) + int(extra or 0) / 100
        except ValueError:
            return 999.0
    try:
        return float(text)
    except ValueError:
        return 999.0


# DB 선수 목록을 팀 ID / API ID 기준으로 인덱싱 (득점자 한글 변환용)
@st.cache_data(ttl=3600)
def get_players_index() -> tuple[dict, dict, list]:
    try:
        rows = select_players_for_ranking()
    except Exception:
        return {}, {}, []

    by_api_id = {}
    by_team = {}
    all_players = []
    for p in rows:
        ko = p.get("player_ko")
        if not ko:
            continue
        item = {
            "player_ko": ko,
            "en_norm": _norm_player_name(p.get("player_en")),
            "api_norm": _norm_player_name(p.get("api_player_name")),
        }
        all_players.append(item)
        if p.get("api_player_id"):
            by_api_id[str(p["api_player_id"])] = ko
        tid = str(p.get("team_id") or "")
        by_team.setdefault(tid, []).append(item)

    return by_api_id, by_team, all_players


def _resolve_scorer_ko(
    raw_name: str,
    scorer_id,
    team_id: str,
    lineup_map: dict,
    by_api_id: dict,
    by_team: dict,
    all_players: list,
) -> str:
    """득점자 ID(lineups.playerKey) + 팀 ID + DB players 매칭으로 한글 이름 반환"""
    suffix = ""
    clean_raw = str(raw_name or "").strip()
    m_suf = re.search(r"\s*(\([^)]+\))\s*$", clean_raw)
    if m_suf:
        suffix = " " + m_suf.group(1)
        clean_raw = clean_raw[: m_suf.start()].strip()

    if scorer_id and str(scorer_id) in by_api_id:
        return by_api_id[str(scorer_id)] + suffix

    # events.homeScorerId/awayScorerId(숫자) <-> detail.lineups.playerKey -> 풀네임(lineupPlayer)
    full_name = lineup_map.get(str(scorer_id or ""), "")
    candidates = [full_name, clean_raw]
    team_pool = by_team.get(str(team_id), [])
    pools = [team_pool, all_players] if "o.g" in suffix.lower() else [team_pool]

    for pool in pools:
        for cand in candidates:
            cn = _norm_player_name(cand)
            if not cn:
                continue
            # 1) 풀네임 정확 일치
            for p in pool:
                if cn in (p["en_norm"], p["api_norm"]):
                    return p["player_ko"] + suffix
            # 2) 이니셜 + 성 ("M. Kudus" -> "Mohammed Kudus")
            toks = cn.split()
            if len(toks) >= 2 and len(toks[0]) == 1:
                init, rest = toks[0], " ".join(toks[1:])
                hits = [
                    p for p in pool
                    if (p["en_norm"].endswith(rest) or p["api_norm"].endswith(rest))
                    and (p["en_norm"].startswith(init) or p["api_norm"].startswith(init))
                ]
                if len(hits) == 1:
                    return hits[0]["player_ko"] + suffix
            # 3) 같은 팀 내 성/이름 단일 토큰 일치 ("Gabriel" -> "Gabriel Magalhaes")
            last = toks[-1] if toks else ""
            if len(last) >= 3:
                hits = [
                    p for p in pool
                    if last in p["en_norm"].split() or last in p["api_norm"].split()
                ]
                if len(hits) == 1:
                    return hits[0]["player_ko"] + suffix

    return str(raw_name or "")


# 경기 상세 이벤트에서 홈/원정 득점자(한글)와 득점 시간 추출
def extract_goal_scorers(detail: dict, home_id: str, away_id: str) -> tuple[list[str], list[str]]:
    by_api_id, by_team, all_players = get_players_index()
    lineup_map = {
        str(x.get("playerKey")): str(x.get("lineupPlayer") or "")
        for x in (detail.get("lineups") or [])
        if x.get("playerKey")
    }

    home_items = []
    away_items = []

    for event in detail.get("events") or []:
        minute = event.get("time") or event.get("timeNum")
        min_text = f"{minute}'" if minute not in (None, "") else ""
        sort_key = _minute_sort_key(minute)

        if event.get("homeScorer"):
            ko_name = _resolve_scorer_ko(
                event["homeScorer"],
                event.get("homeScorerId"),
                home_id,
                lineup_map,
                by_api_id,
                by_team,
                all_players,
            )
            home_items.append((sort_key, f"⚽ {ko_name} {min_text}".strip()))
        elif event.get("awayScorer"):
            ko_name = _resolve_scorer_ko(
                event["awayScorer"],
                event.get("awayScorerId"),
                away_id,
                lineup_map,
                by_api_id,
                by_team,
                all_players,
            )
            away_items.append((sort_key, f"⚽ {ko_name} {min_text}".strip()))

    home_items.sort(key=lambda x: x[0])
    away_items.sort(key=lambda x: x[0])
    return [label for _, label in home_items], [label for _, label in away_items]


# 경기 통계 데이터를 가공해 좌우 막대그래프로 출력
def show_match_statistics(statistics):

    full_time = statistics.get("match", {}).get("fullTime", [])

    if not full_time:
        st.info("경기 통계 정보가 없습니다.")
        return

    # 통계 항목의 영문 이름을 한글로 변환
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

    # 통계 데이터를 항목별로 조회하고 그래프에 사용할 값 계산
    for stat_type, stat_name in stat_names.items():

        for item in reversed(full_time):

            if item.get("type") == stat_type:

                home_value = str(item.get("home", "0"))
                away_value = str(item.get("away", "0"))

                try:
                    home_num = float(home_value.replace("%", ""))
                    away_num = float(away_value.replace("%", ""))
                except (ValueError, TypeError):
                    continue

                max_value = max(home_num, away_num, 1)

                stat_rows.append({
                    "name": stat_name,
                    "home": home_value,
                    "away": away_value,
                    "home_width": home_num / max_value * 100,
                    "away_width": away_num / max_value * 100
                })

                break

    if not stat_rows:
        st.info("표시할 경기 통계 정보가 없습니다.")
        return

    # HOME과 AWAY 제목을 그래프 상단에 배치
    html_content = """
    <div class="match-stats">
        <div class="match-stats-header">
            <div class="home-label">HOME</div>
            <div></div>
            <div class="away-label">AWAY</div>
        </div>
    """

    # 각 통계 항목의 수치와 그래프를 HTML로 생성
    for row in stat_rows:

        name = html.escape(str(row["name"]))
        home = html.escape(str(row["home"]))
        away = html.escape(str(row["away"]))

        home_width = row["home_width"]
        away_width = row["away_width"]

        html_content += f"""
        <div class="match-stat-row">

            <div class="match-stat-values">

                <div class="match-stat-home-value">
                    {home}
                </div>

                <div class="match-stat-name">
                    {name}
                </div>

                <div class="match-stat-away-value">
                    {away}
                </div>

            </div>

            <div class="match-stat-bars">

                <div class="match-stat-home-track">
                    <div
                        class="match-stat-home-bar"
                        style="width: {home_width}%;">
                    </div>
                </div>

                <div class="match-stat-center-line"></div>

                <div class="match-stat-away-track">
                    <div
                        class="match-stat-away-bar"
                        style="width: {away_width}%;">
                    </div>
                </div>

            </div>

        </div>
        """

    html_content += "</div>"

    # 생성한 HTML 그래프를 Streamlit 화면에 출력
    st.html(
        html_content,
    )


# 선택한 경기의 상세 정보와 통계를 조회해 화면에 출력
def show_match_info():

    match_id = st.session_state.get("selected_match_id")

    with st.container(border=True):

        if not match_id:
            st.warning("선택된 경기 정보가 없습니다.")

            if st.button("경기일정으로 돌아가기"):
                st.session_state["league_view"] = "일정"
                st.switch_page("pages/league.py")

            return

        # 경기 ID를 이용해 상세 정보 API 호출
        data, error = call_api(
            f"/api/v1/fixtures/{match_id}/detail"
        )

        if error:
            st.error(error)
            return

        detail = data.get("detail", {})
        statistics = data.get("statistics", {})

        # DB에서 조회한 팀 정보와 API의 경기 정보를 연결
        teams_map = get_teams_by_id()

        home_id = str(detail.get("homeTeamId") or "")
        away_id = str(detail.get("awayTeamId") or "")

        home_db = teams_map.get(home_id, {})
        away_db = teams_map.get(away_id, {})

        # DB에 저장된 한글 팀명을 우선 사용
        home_name = (
            home_db.get("team_name_ko")
            or detail.get("homeTeamName", "홈팀")
        )

        away_name = (
            away_db.get("team_name_ko")
            or detail.get("awayTeamName", "원정팀")
        )

        # API 또는 DB에서 팀 로고 주소 조회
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

        # 홈/원정 득점자(한글) 및 시간 추출
        home_goals, away_goals = extract_goal_scorers(detail, home_id, away_id)

        # 홈/원정 득점자 표시 (기존 데이터 사용)
        def scorer_markup(goals):
            if not goals:
                return '<div class="scoreboard-no-scorer">득점 기록 없음</div>'
            return "".join(
                f'<div class="scoreboard-scorer">{html.escape(str(goal))}</div>'
                for goal in goals
            )

        def logo_markup(url, team_label):
            if not url:
                return '<div class="scoreboard-logo-empty">⚽</div>'
            safe_url = html.escape(str(url), quote=True)
            safe_label = html.escape(str(team_label), quote=True)
            return f'<img class="scoreboard-logo" src="{safe_url}" alt="{safe_label} 로고">'

        status_text = {
            "FINISHED": "경기 종료",
            "FT": "경기 종료",
            "SCHEDULED": "경기 예정",
            "NOT_STARTED": "경기 예정",
            "LIVE": "진행 중",
            "IN_PLAY": "진행 중",
            "HALF_TIME": "하프타임",
            "POSTPONED": "경기 연기",
            "CANCELLED": "경기 취소",
        }.get(str(match_status).upper(), str(match_status or "상태 확인 중"))

        safe_date = html.escape(str(match_date or "날짜 미정"))
        safe_status = html.escape(status_text)
        safe_home = html.escape(str(home_name))
        safe_away = html.escape(str(away_name))
        safe_home_score = html.escape(str(home_score))
        safe_away_score = html.escape(str(away_score))

        # 스코어보드 전체를 하나의 HTML로 렌더링하여 카드 높이와 정렬 유지
        st.html(f"""
        <section class="match-scoreboard">
            <div class="scoreboard-topbar">
                <span class="scoreboard-competition">PREMIER LEAGUE · MATCH CENTER</span>
                <span class="scoreboard-status">{safe_status}</span>
            </div>
            <div class="scoreboard-date">{safe_date}</div>

            <div class="scoreboard-main">
                <div class="scoreboard-team">
                    {logo_markup(home_logo, home_name)}
                    <div class="scoreboard-team-name">{safe_home}</div>
                    <div class="scoreboard-side scoreboard-home">HOME</div>
                </div>

                <div class="scoreboard-result">
                    <div class="scoreboard-score">
                        <span>{safe_home_score}</span>
                        <span class="scoreboard-colon">:</span>
                        <span>{safe_away_score}</span>
                    </div>
                    <div class="scoreboard-result-label">{safe_status}</div>
                </div>

                <div class="scoreboard-team">
                    {logo_markup(away_logo, away_name)}
                    <div class="scoreboard-team-name">{safe_away}</div>
                    <div class="scoreboard-side scoreboard-away">AWAY</div>
                </div>
            </div>

            <div class="scoreboard-scorers">
                <div class="scoreboard-scorer-list">{scorer_markup(home_goals)}</div>
                <div class="scoreboard-scorer-list">{scorer_markup(away_goals)}</div>
            </div>
        </section>
        """)

        st.divider()

        # 경기 통계 정보를 조회하고 그래프로 출력
        st.subheader("경기 통계")

        if statistics:
            show_match_statistics(statistics)
        else:
            st.info("경기 통계 정보가 없습니다.")


        # 경기일정 페이지로 이동
        # [삭제예정]
        # st.divider()
        # if st.button(
        #         "경기일정으로 돌아가기",
        #         use_container_width=True
        # ):
        #     st.session_state["league_view"] = "일정"
        #     st.switch_page("pages/league.py")


# 경기 상세 정보 화면 실행
show_match_info()