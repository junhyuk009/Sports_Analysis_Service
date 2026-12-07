# 실시간 텍스트 중계 페이지 (LIVE MATCH CENTER)
#  - 백엔드 스케줄러가 30초마다 Goal API 를 조회해 메모리 캐시에 저장
#  - 이 페이지는 15초마다 캐시만 다시 읽음 (st.fragment run_every)
#
#  [화면 구성]
#   ① 제목 + 시즌        ② 경기 날짜      ③ 점수판 (라운드·경기장, LIVE 배지, 득점자)
#   ④ 실시간 중계 (이벤트 + 텍스트 중계)   ⑤⑥ 선발 라인업 (포메이션, 없으면 명단만)
#   ⑦ 최종 수신 시각
import html
from datetime import datetime

import streamlit as st
from common.header import show_header
from common.api import get_live_matches, get_live_match
from common.style import hide_sidebar

show_header() # 상단 바
hide_sidebar() # 사이드바 숨김

st.set_page_config(
    page_title="축구 승부 예측 서비스",
    page_icon="⚽",
    layout="wide"
)

REFRESH_SECONDS = 15
WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]

# ----------------------------------------------------------------------
# 스타일
# ----------------------------------------------------------------------
st.markdown("""
<style>
:root { --lv-accent: #D4F25C; --lv-card: #1B2420; --lv-line: rgba(255,255,255,0.08); --lv-sub: #9AA39E; }

.lv-eyebrow { color: var(--lv-accent); font-size: 0.75rem; font-weight: 700; letter-spacing: .08em; }
.lv-title   { font-size: 1.9rem; font-weight: 800; margin: 2px 0 8px; }
.lv-season  { color: var(--lv-sub); font-size: 0.8rem; text-align: right; padding-top: 6px; }
.lv-chip    { display: inline-block; background: var(--lv-accent); color: #111; font-weight: 700;
              font-size: 0.8rem; padding: 4px 12px; border-radius: 6px; margin-bottom: 14px; }

.lv-board   { background: var(--lv-card); border: 1px solid var(--lv-line); border-radius: 14px;
              padding: 16px 24px 22px; margin-bottom: 18px; }
.lv-board-top { display: flex; justify-content: space-between; align-items: center;
                color: var(--lv-sub); font-size: 0.75rem; letter-spacing: .04em; }
.lv-badge   { background: var(--lv-accent); color: #111; font-weight: 700; font-size: 0.8rem;
              padding: 4px 12px; border-radius: 6px; }
.lv-badge.end { background: #3A4440; color: #ddd; }
.lv-teams   { display: grid; grid-template-columns: 1fr auto 1fr; align-items: start; margin-top: 10px; }
.lv-score   { align-self: center; }
.lv-team    { text-align: center; }
.lv-team img { width: 44px; height: 44px; object-fit: contain; }
.lv-team-name { font-size: clamp(1.1rem, 2.2vw, 1.6rem); font-weight: 800; text-transform: uppercase; margin-top: 4px; }
.lv-scorers { color: var(--lv-sub); font-size: 0.8rem; margin-top: 4px; min-height: 1.2em; }
.lv-score   { font-size: 3rem; font-weight: 800; padding: 0 28px; }

.lv-head    { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
.lv-head b  { font-size: 1.1rem; }
.lv-auto    { color: var(--lv-accent); font-size: 0.75rem; }

.lv-feed    { max-height: 560px; overflow-y: auto; }
.lv-item    { display: grid; grid-template-columns: 48px 64px 1fr; gap: 6px; padding: 12px 8px;
              border-bottom: 1px solid var(--lv-line); }
.lv-item.goal { background: rgba(212,242,92,0.10); border-radius: 8px; border-bottom: none; }
.lv-min     { font-weight: 800; font-size: 1.05rem; }
.lv-item.goal .lv-min, .lv-item.goal .lv-label { color: var(--lv-accent); }
.lv-label   { color: var(--lv-sub); font-size: 0.75rem; font-weight: 700; padding-top: 3px; }
.lv-label.yellow { color: #F5C518; } .lv-label.red { color: #FF5A5A; }
.lv-body b  { display: block; font-size: 0.92rem; }
.lv-body small { color: var(--lv-sub); font-size: 0.78rem; }
.lv-item.minor { opacity: .55; padding: 6px 8px; }

.lv-formation { color: var(--lv-accent); font-size: 0.8rem; font-weight: 700; }
.lv-pitch   { background: linear-gradient(#25402F, #1F3727); border: 1px solid var(--lv-line);
              border-radius: 10px; padding: 18px 8px; }
.lv-row     { display: flex; justify-content: space-around; margin: 14px 0; }
.lv-row.half { border-top: 1px solid rgba(255,255,255,0.15); }
.lv-player  { text-align: center; width: 70px; font-size: 0.7rem; color: #E6ECE8; }
.lv-num     { display: inline-block; min-width: 28px; padding: 4px 0; border-radius: 5px;
              background: #E8ECE9; color: #1B2420; font-weight: 800; font-size: 0.8rem; margin-bottom: 3px; }
.lv-num.hot { background: var(--lv-accent); }
.lv-pname   { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.lv-list    { width: 100%; font-size: 0.85rem; border-collapse: collapse; }
.lv-list td { padding: 6px 4px; border-bottom: 1px solid var(--lv-line); }
.lv-list td.n { width: 36px; font-weight: 800; color: var(--lv-accent); }
.lv-list td.p { width: 48px; color: var(--lv-sub); font-size: 0.75rem; }
.lv-foot    { color: var(--lv-sub); font-size: 0.75rem; margin-top: 10px; }
</style>
""", unsafe_allow_html=True)


def esc(value):
    return html.escape(str(value)) if value not in (None, "") else ""


def season_label(kickoff):
    """8월~ : 2026/27 시즌"""
    year = kickoff.year if kickoff.month >= 8 else kickoff.year - 1
    return f"{year}/{str(year + 1)[-2:]} 시즌"


def date_chip(kickoff):
    text = f"{kickoff.strftime('%m.%d')} {WEEKDAYS[kickoff.weekday()]}"
    if kickoff.date() == datetime.now(kickoff.tzinfo).date():
        text += " · 오늘"
    return f"<span class='lv-chip'>{text}</span>"


def status_badge(match):
    if match["is_finished"]:
        return "<span class='lv-badge end'>종료</span>"
    minute = str(match.get("minute") or "")
    if minute.lower() == "half time" or match.get("period") == "HALF_TIME":
        return "<span class='lv-badge'>● 하프타임</span>"
    if minute:
        minute = f"{minute}'" if minute[-1].isdigit() else minute
        return f"<span class='lv-badge'>● LIVE {esc(minute)}</span>"
    return f"<span class='lv-badge'>{esc(match['status_label'])}</span>"


# ----------------------------------------------------------------------
# ③ 점수판
# ----------------------------------------------------------------------
def scoreboard_html(match):
    round_text = match.get("round")
    if round_text and str(round_text).isdigit():
        round_text = f"{round_text}R"
    top_left = " · ".join(esc(x) for x in ["PREMIER LEAGUE", round_text, match.get("stadium")] if x)

    def team_block(team, scorers):
        logo = f"<img src='{esc(team['image'])}'>" if team.get("image") else ""
        return (f"<div class='lv-team'>{logo}"
                f"<div class='lv-team-name'>{esc(team['name'] or '-')}</div>"
                f"<div class='lv-scorers'>{' · '.join(esc(s) for s in scorers)}</div></div>")

    home = match["home_score"] if match["home_score"] is not None else 0
    away = match["away_score"] if match["away_score"] is not None else 0

    return (f"<div class='lv-board'>"
            f"<div class='lv-board-top'><span>{top_left}</span>{status_badge(match)}</div>"
            f"<div class='lv-teams'>"
            f"{team_block(match['home_team'], match.get('home_scorers', []))}"
            f"<div class='lv-score'>{home} : {away}</div>"
            f"{team_block(match['away_team'], match.get('away_scorers', []))}"
            f"</div></div>")


# ----------------------------------------------------------------------
# ④ 실시간 중계
# ----------------------------------------------------------------------
def feed_html(feed, only_major):
    items = [item for item in feed if not (only_major and item.get("minor"))]
    if not items:
        return "<div class='lv-item'><div></div><div></div><div class='lv-body'><small>아직 중계 내용이 없습니다.</small></div></div>"

    rows = []
    for item in items:
        classes = ["lv-item"]
        if item["type"] == "GOAL":
            classes.append("goal")
        if item.get("minor"):
            classes.append("minor")

        label_class = "lv-label"
        if item["type"] == "CARD":
            label_class += " red" if item.get("red") else " yellow"

        detail = f"<small>{esc(item['detail'])}</small>" if item.get("detail") else ""
        rows.append(
            f"<div class='{' '.join(classes)}'>"
            f"<div class='lv-min'>{esc(item['minute'])}</div>"
            f"<div class='{label_class}'>{esc(item['label'])}</div>"
            f"<div class='lv-body'><b>{esc(item['title'])}</b>{detail}</div>"
            f"</div>"
        )
    return f"<div class='lv-feed'>{''.join(rows)}</div>"


# ----------------------------------------------------------------------
# ⑤ 선발 라인업 (포메이션 / 명단)
# ----------------------------------------------------------------------
def lineup_html(lineup, scorers):
    """포메이션이 있으면 경기장 그림, 없으면 선발 명단 표"""
    scorer_names = " ".join(scorers).lower()

    def is_hot(name):  # 이 경기 득점자는 번호를 강조
        last = str(name or "").split(" ")[-1].lower()
        return bool(last) and last in scorer_names

    if lineup.get("rows"):
        rows_html = []
        total = len(lineup["rows"])
        for index, row in enumerate(lineup["rows"]):
            half = " half" if index == total // 2 and total > 2 else ""   # 하프라인 (미드필더 / 수비 사이)
            players = "".join(
                f"<div class='lv-player'>"
                f"<span class='lv-num{' hot' if is_hot(p['name']) else ''}'>{esc(p['number'])}</span>"
                f"<span class='lv-pname'>{esc(p['name'])}</span></div>"
                for p in row
            )
            rows_html.append(f"<div class='lv-row{half}'>{players}</div>")
        return f"<div class='lv-pitch'>{''.join(rows_html)}</div>"

    if lineup.get("players"):
        rows = "".join(
            f"<tr><td class='n'>{esc(p['number'])}</td><td>{esc(p['name'])}</td><td class='p'>{esc(p['position'])}</td></tr>"
            for p in lineup["players"]
        )
        return f"<table class='lv-list'>{rows}</table>"

    return "<div class='lv-foot'>라인업이 아직 발표되지 않았습니다.</div>"


# ----------------------------------------------------------------------
# 경기 없을 때
# ----------------------------------------------------------------------
def show_no_match(data):
    st.info("지금 진행 중인 EPL 경기가 없습니다.")
    next_match = data.get("next_match")
    if next_match:
        kickoff = datetime.fromisoformat(next_match["kickoff"])
        st.markdown(
            f"{date_chip(kickoff)}<div class='lv-board'><div class='lv-board-top'>"
            f"<span>다음 경기 · {kickoff.strftime('%H:%M')} 킥오프</span></div>"
            f"<div class='lv-teams'>"
            f"<div class='lv-team'><div class='lv-team-name'>{esc(next_match['home_team']['name'])}</div></div>"
            f"<div class='lv-score'>vs</div>"
            f"<div class='lv-team'><div class='lv-team-name'>{esc(next_match['away_team']['name'])}</div></div>"
            f"</div></div>",
            unsafe_allow_html=True,
        )
    if data.get("last_error"):
        st.caption(f"최근 오류: {data['last_error']}")


# ----------------------------------------------------------------------
# 본문 (15초마다 이 부분만 새로고침)
# ----------------------------------------------------------------------
@st.fragment(run_every=REFRESH_SECONDS)
def live_section():
    data, error = get_live_matches()

    if error:
        st.error(error)
        return

    matches = data["matches"]
    if not matches:
        show_no_match(data)
        return

    # 경기 선택 (여러 경기 동시 진행)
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
        st.radio("경기 선택", options=match_ids, format_func=lambda i: labels[i],
                 key="live_match_id", horizontal=True, label_visibility="collapsed")

    detail, error = get_live_match(st.session_state.live_match_id)
    if error:
        st.warning(error)
        return

    kickoff = datetime.fromisoformat(detail["kickoff"])

    # ② 날짜 + ③ 점수판
    st.markdown(date_chip(kickoff) + scoreboard_html(detail), unsafe_allow_html=True)

    feed_col, lineup_col = st.columns([1.45, 1], gap="medium")

    # ④ 실시간 중계
    with feed_col:
        with st.container(border=True):
            st.markdown("<div class='lv-head'><b>실시간 중계</b>"
                        + ("" if detail["is_finished"] else "<span class='lv-auto'>● 자동 업데이트 중</span>")
                        + "</div>", unsafe_allow_html=True)
            only_major = st.toggle("주요 장면만 보기", value=True, key="live_only_major",
                                   help="볼 점유, 골킥, 스로인 같은 장면을 숨깁니다")
            st.markdown(feed_html(detail.get("feed", []), only_major), unsafe_allow_html=True)

    # ⑤ 선발 라인업
    with lineup_col:
        with st.container(border=True):
            st.markdown("<div class='lv-head'><b>선발 라인업</b></div>", unsafe_allow_html=True)

            lineups = detail.get("lineups") or {}
            side = st.segmented_control(
                "팀", options=["home", "away"], default="home", key="live_lineup_side",
                format_func=lambda s: detail["home_team"]["name"] if s == "home" else detail["away_team"]["name"],
                label_visibility="collapsed",
            ) or "home"

            lineup = lineups.get(side) or {}
            team = detail["home_team"] if side == "home" else detail["away_team"]
            scorers = detail.get("home_scorers" if side == "home" else "away_scorers", [])

            formation = f" · {esc(lineup['formation'])}" if lineup.get("formation") else ""
            st.markdown(f"<div class='lv-formation'>{esc(team['name'])}{formation}</div>", unsafe_allow_html=True)
            st.markdown(lineup_html(lineup, scorers), unsafe_allow_html=True)

    # ⑦ 최종 수신 시각
    st.markdown(
        f"<div class='lv-foot'>이벤트 수신에 지연이 발생할 수 있습니다 · 최종 수신 {detail['updated_at'][11:19]} KST"
        f" · {REFRESH_SECONDS}초마다 자동 새로고침</div>",
        unsafe_allow_html=True,
    )


# ----------------------------------------------------------------------
# ① 제목
# ----------------------------------------------------------------------
title_col, season_col = st.columns([3, 1])
with title_col:
    st.markdown("<div class='lv-eyebrow'>LIVE MATCH CENTER</div>"
                "<div class='lv-title'>경기의 순간을 놓치지 마세요</div>", unsafe_allow_html=True)
with season_col:
    st.markdown(f"<div class='lv-season'>{season_label(datetime.now())} · Premier League</div>",
                unsafe_allow_html=True)

live_section()
