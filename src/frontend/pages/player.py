# 선수 상세 정보 페이지 >> 팀 상세정보 페이지
# 진입: team.py 의 "상세보기" → ?player_id=<players.id>
# 선수 ID 가 없으면 팀 상세(team.py)로 돌려보냄
import html

import streamlit as st
from common.header import show_header
from common.style import hide_sidebar
from common.api import get_player, get_player_recent, get_player_stats, get_team_players

st.set_page_config(
    page_title="Player Information",
    layout="wide",
    initial_sidebar_state="collapsed"
)

show_header()   # 상단 바
hide_sidebar()  # 사이드바 숨김

st.set_page_config(
    page_title="축구 승부 예측 서비스",
    page_icon="⚽",
    layout="wide"
)

ACCENT = "#C8F04B"  # 디자인 포인트 컬러 (라임)


# ----------------------------------------------------------------------
# 0. 선수 ID 확인 (URL → 세션 순서) / 없으면 팀 페이지로
# ----------------------------------------------------------------------
def resolve_player_id():
    raw = st.query_params.get("player_id") or st.session_state.get("selected_player_id")
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


player_id = resolve_player_id()
if player_id is None:
    st.switch_page("pages/team.py")

# 새로고침해도 유지되도록 URL / 세션 양쪽에 저장
st.session_state.selected_player_id = player_id
st.query_params["player_id"] = str(player_id)

player, error = get_player(player_id)
if error:
    st.error(f"선수 정보를 불러오지 못했습니다. {error}")
    if st.button("← 팀 페이지로 돌아가기"):
        st.switch_page("pages/team.py")
    st.stop()

# 팀 선수단 (팀 내 순위 계산용) - 실패해도 페이지는 계속 표시
team_players, _ = get_team_players(player["team_id"]) if player.get("team_id") else ([], None)
team_players = team_players or []

# Goal API 와 매칭된 선수인지 (api_player_id 없으면 시즌/최근 기록 대신 "추후 업데이트" 안내)
has_api_data = bool(player.get("api_player_id"))

# 시즌 통계 (Goal API) - 실패해도 DB 값으로 페이지 표시 / 매칭 안 된 선수는 호출 안 함
stats_data, stats_error = get_player_stats(player_id) if has_api_data else ({}, None)
stats_data = stats_data or {}
stats = stats_data.get("stats") or {}
api_rank = stats_data.get("team_rank") or {}
team_max = stats_data.get("team_max") or {}
api_profile = stats_data.get("profile") or {}  # Goal API /players/{id} 프로필 (DB 보충용)


# ----------------------------------------------------------------------
# 표시용 값 정리
# ----------------------------------------------------------------------
def esc(value, default="-"):
    """HTML 에 넣을 값 이스케이프 (None → 기본값)"""
    return html.escape(str(value)) if value not in (None, "") else default


def html_block(text):
    """
    여러 줄 HTML → 한 줄로 (st.markdown 에 그대로 넣으면
    빈 줄 / 4칸 이상 들여쓰기 줄부터 코드 블록으로 보이는 문제 방지)
    """
    return "".join(line.strip() for line in text.splitlines())


def back_to_team_button():
    """⑥ 팀 선수단으로 돌아가기"""
    st.write("")
    if st.button(f"← {team_ko} 선수단으로 돌아가기", type="tertiary"):
        if player.get("team_id"):
            st.session_state.selected_team_id = player["team_id"]
        st.switch_page(
            "pages/team.py",
            query_params={"team_id": player["team_id"]} if player.get("team_id") else None
        )


def to_int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


name_en = player.get("player_en") or player.get("player_ko") or "-"
name_ko = player.get("player_ko") or name_en
team_en = player.get("team_en") or "-"
team_ko = player.get("team_ko") or team_en
number = player.get("number")
goals = stats.get("goals") if stats.get("goals") is not None else player.get("goals", 0)
assists = stats.get("assists") if stats.get("assists") is not None else player.get("assists", 0)
appearances = stats.get("appearances")
rating = stats.get("rating")

POSITION_LABELS = {"GK": "GOALKEEPER", "DF": "DEFENDER", "MF": "MIDFIELDER", "FW": "FORWARD"}
position = (player.get("position") or api_profile.get("position") or "").upper()
position_label = POSITION_LABELS.get(position, position or "-")
image_url = player.get("image_url") or api_profile.get("image")

profile_items = [
    # 생년월일은 API 값 우선 (DB 는 연도만 있음)
    api_profile.get("birthdate")
    or (f"{player['birth_year']}년생" if player.get("birth_year") else None),
    f"만 {api_profile.get('age') or player.get('age')}세"
    if (api_profile.get("age") or player.get("age")) else None,
    player.get("country"),
    f"{player['height_cm']}cm" if player.get("height_cm") else None,
]
profile_line = " · ".join(esc(item) for item in profile_items if item)


# 팀 내 순위 - API 통계 기준이 우선, 없으면 DB 선수단(득점/도움)으로 계산
def team_rank(key):
    if api_rank.get(key):
        return api_rank[key]
    mine = to_int(player.get(key))
    values = sorted((to_int(p.get(key)) for p in team_players), reverse=True)
    if not values or mine <= 0:
        return None
    return values.index(mine) + 1


goal_rank = team_rank("goals")
assist_rank = team_rank("assists")
rating_rank = api_rank.get("rating")


def rank_text(rank):
    if rank is None:
        return ""
    return "팀 내 최다" if rank == 1 else f"팀 내 {rank}위"


# ----------------------------------------------------------------------
# 스타일
# ----------------------------------------------------------------------
st.markdown(f"""
<style>
.player-hero {{
    background: linear-gradient(135deg, #1f2a1f 0%, #18201a 100%);
    border: 1px solid #2c3a2c;
    border-radius: 16px;
    padding: 28px 36px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 24px;
}}
.player-hero .team-pos {{
    color: {ACCENT};
    font-size: 0.75rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    margin-bottom: 8px;
}}
.player-hero .name-en {{
    color: #ffffff;
    font-size: 3rem;
    font-weight: 900;
    line-height: 1.1;
    margin: 0;
}}
.player-hero .name-ko {{
    color: #e8e8e8;
    font-size: 1.15rem;
    font-weight: 600;
    margin: 6px 0 18px;
}}
.player-hero .profile {{
    color: #9aa39a;
    font-size: 0.85rem;
}}
.player-hero .number-box {{
    text-align: center;
    min-width: 160px;
}}
.player-hero .number {{
    color: {ACCENT};
    font-size: 6.5rem;
    font-weight: 900;
    line-height: 1;
}}
.player-hero .pos-label {{
    color: {ACCENT};
    font-size: 0.7rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    margin-top: 6px;
}}
.player-hero img.photo {{
    width: 120px;
    height: 120px;
    object-fit: cover;
    border-radius: 50%;
    border: 2px solid #2c3a2c;
}}
.stat-sub {{
    color: #8b8f8b;
    font-size: 0.75rem;
    text-align: right;
    margin-top: -6px;
}}
.player-hero .badge {{
    display: inline-block;
    margin-left: 8px;
    padding: 1px 8px;
    border-radius: 999px;
    border: 1px solid {ACCENT};
    color: {ACCENT};
    font-size: 0.65rem;
}}
.player-hero .badge.injured {{ border-color: #ff6b6b; color: #ff6b6b; }}
.pending-box {{
    border: 1px dashed #3a463a;
    border-radius: 12px;
    padding: 40px 24px;
    text-align: center;
    background: #141a15;
}}
.pending-title {{ color: #e8e8e8; font-size: 1.05rem; font-weight: 700; }}
.pending-sub {{ color: #8b8f8b; font-size: 0.85rem; margin-top: 8px; }}
.season-row {{
    display: grid;
    grid-template-columns: 90px 1fr 80px;
    align-items: center;
    gap: 16px;
    padding: 12px 0;
}}
.season-row .label {{ color: #b8bdb8; font-size: 0.85rem; }}
.season-row .track {{
    height: 6px;
    background: #2a302a;
    border-radius: 3px;
    overflow: hidden;
}}
.season-row .fill {{ height: 100%; background: {ACCENT}; border-radius: 3px; }}
.season-row .value {{ color: #ffffff; font-weight: 700; text-align: right; }}
.season-note {{ color: #8b8f8b; font-size: 0.75rem; margin-top: 4px; }}
.recent-table {{ width: 100%; border-collapse: collapse; font-size: 0.85rem; }}
.recent-table th {{
    color: #8b8f8b; font-weight: 500; font-size: 0.75rem;
    text-align: center; padding: 6px 4px; border-bottom: 1px solid #2a302a;
}}
.recent-table th:first-child, .recent-table td:first-child {{ text-align: left; }}
.recent-table td {{ color: #e8e8e8; text-align: center; padding: 10px 4px; border-bottom: 1px solid #1f241f; }}
.recent-table tr.dim td {{ color: #6b706b; }}
.recent-table .opp {{ display: flex; align-items: center; gap: 8px; }}
.recent-table .opp img {{ width: 20px; height: 20px; object-fit: contain; }}
.recent-table .date {{ color: #8b8f8b; font-size: 0.75rem; }}
.recent-table .hit {{ color: {ACCENT}; font-weight: 700; }}
.recent-table .res {{
    display: inline-block; min-width: 54px; padding: 2px 6px; border-radius: 6px;
    font-size: 0.75rem; font-weight: 700;
}}
.recent-table .res.W {{ background: rgba(200,240,75,0.15); color: {ACCENT}; }}
.recent-table .res.D {{ background: #2a302a; color: #b8bdb8; }}
.recent-table .res.L {{ background: rgba(255,107,107,0.12); color: #ff6b6b; }}
.recent-table .card-y {{ color: #f5c542; }}
.recent-table .card-r {{ color: #ff6b6b; }}
[class*="st-key-stat_accent_"] [data-testid="stMetricValue"] {{
    color: {ACCENT};
}}
</style>
""", unsafe_allow_html=True)


# ----------------------------------------------------------------------
# ① 브레드크럼
# ----------------------------------------------------------------------
crumb_left, crumb_right = st.columns([4, 1])
crumb_left.caption(f"리그 & 팀 / {team_ko} / {name_ko}")
crumb_right.caption(
    "현재 시즌 · Goal API" if stats_data.get("source") == "player" else "현재 시즌 · DB 데이터"
)


# ----------------------------------------------------------------------
# ② 선수 프로필 카드
# ----------------------------------------------------------------------
photo_html = (
    f'<img class="photo" src="{esc(image_url)}" alt="{esc(name_en)}">'
    if image_url else ""
)
badges = "".join([
    '<span class="badge">CAPTAIN</span>' if api_profile.get("is_captain") else "",
    '<span class="badge injured">부상</span>' if api_profile.get("injured") else "",
])
number_text = f"{number:02d}" if isinstance(number, int) else "-"

st.markdown(html_block(f"""
<div class="player-hero">
    <div style="display:flex; align-items:center; gap:28px;">
        {photo_html}
        <div>
            <div class="team-pos">{esc(team_en).upper()} / {esc(position_label)} {badges}</div>
            <p class="name-en">{esc(name_en).upper()}</p>
            <p class="name-ko">{esc(name_ko)}</p>
            <div class="profile">{profile_line or "-"}</div>
        </div>
    </div>
    <div class="number-box">
        <div class="number">{number_text}</div>
        <div class="pos-label">{esc(position_label)}</div>
    </div>
</div>
"""), unsafe_allow_html=True)

st.write("")


# ----------------------------------------------------------------------
# Goal API 와 매칭 안 된 선수 → 기록 영역(③④⑤) 대신 안내 문구만 표시
# ----------------------------------------------------------------------
if not has_api_data:
    st.markdown(html_block("""
    <div class="pending-box">
        <div class="pending-title">해당 플레이어 정보는 추후 업데이트 예정입니다.</div>
        <div class="pending-sub">시즌 기록과 최근 출전 기록은 데이터 연동이 완료되면 표시됩니다.</div>
    </div>
    """), unsafe_allow_html=True)
    back_to_team_button()
    st.stop()


# ----------------------------------------------------------------------
# ③ 요약 카드 (출전 / 득점 / 도움 / 평균 평점)
# ----------------------------------------------------------------------
def stat_card(column, key, label, value, sub="", accent=False):
    # accent=True 이면 숫자를 포인트 컬러로 (.st-key-stat_accent_* CSS)
    container_key = f"stat_accent_{key}" if accent else f"stat_{key}"
    with column:
        with st.container(border=True, key=container_key):
            st.metric(label, "-" if value is None else value)
            st.markdown(f'<div class="stat-sub">{esc(sub, "&nbsp;")}</div>', unsafe_allow_html=True)


goals_per_game = (
    f"경기당 {goals / appearances:.2f}골" if appearances and goals is not None else ""
)
cards_text = (
    f"경고 {stats['yellow_cards']} · 퇴장 {stats.get('red_cards') or 0}"
    if stats.get("yellow_cards") is not None else ""
)

c1, c2, c3, c4 = st.columns(4)
stat_card(c1, "apps", "출전 경기", appearances, cards_text)
stat_card(c2, "goals", "득점", goals, rank_text(goal_rank) or goals_per_game)
stat_card(c3, "assists", "도움", assists, rank_text(assist_rank), accent=assist_rank == 1)
stat_card(c4, "rating", "평균 평점", f"{rating:.2f}" if rating else None,
          rank_text(rating_rank).replace("최다", "최고"))


# ----------------------------------------------------------------------
# ④ 시즌 기록 (막대 = 팀 내 최고 기록 대비, 패스 성공률은 100% 기준)
#    값이 없는 항목은 자동으로 숨김
# ----------------------------------------------------------------------
def ratio(value, maximum):
    if not value or not maximum:
        return 0
    return max(0.0, min(1.0, value / maximum))


def count_row(label, key, unit="회"):
    """횟수 항목 - 막대는 팀 내 최고 기록 대비"""
    value = stats.get(key)
    return (label, value, f"{value:,}{unit}" if value is not None else "", ratio(value, team_max.get(key)))


def rate_row(label, key, detail_keys=None):
    """비율 항목 - 막대는 100% 기준, 옆에 (성공/시도) 표시"""
    value = stats.get(key)
    detail = ""
    if detail_keys and value is not None:
        done, total = (stats.get(k) for k in detail_keys)
        detail = f" ({done}/{total})"
    return (label, value, f"{value}%{detail}" if value is not None else "", ratio(value, 100))


# 포지션별로 보여줄 기록 (값이 없는 항목은 아래에서 자동 제외)
common_rows = [count_row("출전 시간", "minutes", "분")]
position_rows = {
    "GK": [
        count_row("선방", "saves"),
        count_row("실점", "goals_conceded", "골"),
        rate_row("패스 성공률", "pass_accuracy"),
        count_row("클리어링", "clearances"),
    ],
    "DF": [
        count_row("태클", "tackles"),
        count_row("인터셉트", "interceptions"),
        count_row("클리어링", "clearances"),
        rate_row("경합 승률", "duel_rate", ("duels_won", "duels_total")),
        rate_row("패스 성공률", "pass_accuracy", ("accurate_passes", "passes")),
    ],
    "MF": [
        count_row("기회 창출", "key_passes"),
        rate_row("패스 성공률", "pass_accuracy", ("accurate_passes", "passes")),
        count_row("태클", "tackles"),
        rate_row("경합 승률", "duel_rate", ("duels_won", "duels_total")),
        count_row("슈팅", "shots"),
    ],
    "FW": [
        count_row("슈팅", "shots"),
        count_row("기회 창출", "key_passes"),
        rate_row("드리블 성공률", "dribble_rate", ("dribbles", "dribble_attempts")),
        rate_row("경합 승률", "duel_rate", ("duels_won", "duels_total")),
        rate_row("패스 성공률", "pass_accuracy", ("accurate_passes", "passes")),
    ],
}
season_rows = common_rows + position_rows.get(position, position_rows["MF"])
season_rows = [row for row in season_rows if row[1] is not None]

# 포지션 항목이 모두 비어 있으면 → 다른 포지션 항목 중 값이 있는 것이라도 표시
if not season_rows:
    seen = set()
    for row in common_rows + [r for rows in position_rows.values() for r in rows]:
        if row[1] is not None and row[0] not in seen:
            seen.add(row[0])
            season_rows.append(row)
    season_rows = season_rows[:5]

left, right = st.columns(2, gap="medium")

with left:
    with st.container(border=True):
        title_col, league_col = st.columns([3, 1])
        title_col.subheader("시즌 기록")
        league_col.caption("Premier League")

        if not player.get("api_player_id"):
            st.info("외부 API 와 매칭되지 않은 선수라 상세 기록이 없습니다.")
        elif stats_error:
            st.warning(f"시즌 기록을 불러오지 못했습니다. {stats_error}")
        elif not season_rows:
            apps_text = f"{appearances}경기 출전 · " if appearances else ""
            st.caption(
                f"{apps_text}Goal API 에 이 선수의 세부 기록(태클·패스·평점 등)이 아직 없습니다. "
                "출전·골·도움·카드만 표시됩니다."
            )
        else:
            rows_html = "".join(
                f'''<div class="season-row">
                    <span class="label">{esc(label)}</span>
                    <div class="track"><div class="fill" style="width:{bar * 100:.0f}%"></div></div>
                    <span class="value">{esc(text)}</span>
                </div>'''
                for label, _, text, bar in season_rows
            )
            st.markdown(html_block(rows_html), unsafe_allow_html=True)
            st.markdown(
                '<div class="season-note">막대: 횟수는 팀 내 최고 기록 대비 · 비율은 100% 기준</div>',
                unsafe_allow_html=True
            )

# ----------------------------------------------------------------------
# ⑤ 최근 출전 기록 (팀 최근 종료 경기 5개 기준, DB match_player_stats 만 읽음)
# ----------------------------------------------------------------------
RESULT_LABELS = {"W": "승", "D": "무", "L": "패"}


def minutes_cell(row):
    """출전 칸: 90' / 61' (교체 아웃) / 29' (교체 투입) / 벤치 / 명단 제외"""
    role = row.get("role")
    if role == "start":
        note = f" <span class='date'>({row['sub_out']}' 교체)</span>" if row.get("sub_out") else ""
        return f"{row['minutes']}'{note}"
    if role == "sub_in":
        return f"{row['minutes']}' <span class='date'>({row['sub_in']}' 투입)</span>"
    return {
        "bench": "벤치",
        "not_in_squad": "명단 제외",
        "pending": "집계 중",   # 경기 끝난 뒤 스케줄러(30분 간격)가 아직 수집 전
        "unknown": "정보 없음",  # Goal API 에 라인업이 없는 경기
    }.get(role, "-")


def count_cell(value):
    return f"<span class='hit'>{value}</span>" if value else "0"


def cards_cell(row):
    marks = "<span class='card-y'>■</span>" * (row.get("yellow_cards") or 0)
    marks += "<span class='card-r'>■</span>" * (row.get("red_cards") or 0)
    return marks or "-"


with right:
    with st.container(border=True):
        st.subheader("최근 출전 기록")

        recent, recent_error = get_player_recent(player_id)
        recent_rows = (recent or {}).get("matches") or []

        if recent_error:
            st.warning(f"최근 출전 기록을 불러오지 못했습니다. {recent_error}")
        elif not recent_rows:
            st.caption("아직 종료된 팀 경기 기록이 없습니다.")
        else:
            body = ""
            for row in recent_rows:
                played = row.get("role") in ("start", "sub_in")
                place = "홈" if row.get("is_home") else "원정"
                logo = (
                    f"<img src='{esc(row['opponent_image'])}'>" if row.get("opponent_image") else ""
                )
                result = row.get("result")
                result_html = (
                    f"<span class='res {result}'>{RESULT_LABELS[result]} {esc(row.get('score'))}</span>"
                    if result in RESULT_LABELS else "-"
                )
                body += f"""
                <tr class="{'' if played else 'dim'}">
                    <td><div class="opp">{logo}<div>{esc(row.get('opponent'))}
                        <div class="date">{esc((row.get('date') or '')[5:].replace('-', '.'))} · {place}</div></div></div></td>
                    <td>{minutes_cell(row)}</td>
                    <td>{count_cell(row.get('goals')) if played else '-'}</td>
                    <td>{count_cell(row.get('assists')) if played else '-'}</td>
                    <td>{cards_cell(row) if played else '-'}</td>
                    <td>{result_html}</td>
                </tr>"""

            table_html = f"""
            <table class="recent-table">
                <thead><tr>
                    <th>경기</th><th>출전</th><th>득점</th><th>도움</th><th>카드</th><th>결과</th>
                </tr></thead>
                <tbody>{body}</tbody>
            </table>
            <div class="season-note">출전 시간은 교체·퇴장 시간 기준 추정치 (추가시간 제외)</div>
            """
            st.markdown(html_block(table_html), unsafe_allow_html=True)


# ----------------------------------------------------------------------
# ⑥ 팀 선수단으로 돌아가기
# ----------------------------------------------------------------------
back_to_team_button()
