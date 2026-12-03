import streamlit as st
import psycopg
import requests
from common.api import API_BASE_URL

from pathlib import Path
from datetime import date, datetime, timedelta
from src.backend.database.db import DATABASE_URL, SQL_DIR


# DB 함수
def execute_sql(filename, params=None, fetch="all"):
    """SQL 파일 실행"""
    sql_path = Path(SQL_DIR) / filename
    sql = sql_path.read_text(encoding="utf-8")

    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)

            if fetch == "one":
                return cur.fetchone()

            if fetch == "all":
                return cur.fetchall()


def update_user_team(team_id, user_id):
    """사용자 팀 선택 저장"""
    execute_sql(
        "update_user_team.sql",
        (team_id, user_id),
        fetch=None
    )


@st.cache_data(ttl=3600)
def get_teams():
    """전체 팀 목록 조회"""
    return execute_sql("get_teams.sql")


def get_user_team(user_id):
    """사용자가 선택한 팀 조회"""
    return execute_sql(
        "get_user_team.sql",
        (user_id,),
        fetch="one"
    )


def get_team_cheer_info(team_id):
    """팀 응원 문구 및 대표 색상 조회"""
    return execute_sql(
        "select_team_cheer_info.sql",
        (team_id,),
        fetch="one"
    )


# Goal API 함수
@st.cache_data(ttl=3600)
def get_team_info(team_id):
    """선택한 팀의 기본 정보 조회"""

    try:
        response = requests.get(
            f"{API_BASE_URL}/api/v1/team",
            timeout=15
        )

        response.raise_for_status()
        teams = response.json()

        # 선택한 팀 ID와 일치하는 팀 검색
        for team in teams:
            if str(team["id"]) == str(team_id):
                return team

        return None

    except requests.RequestException as e:
        st.error(f"팀 정보를 불러오지 못했습니다: {e}")
        return None


@st.cache_data(ttl=60)
def get_team_standing(team_id):
    """선택한 팀의 시즌 성적 조회"""

    try:
        response = requests.get(
            f"{API_BASE_URL}/api/v1/standings",
            params={"my_team_id": team_id},
            timeout=15
        )

        response.raise_for_status()
        data = response.json()

        # 내 응원팀 데이터 찾기
        for row in data.get("rows", []):
            if row.get("is_my_team"):
                return row

        return None

    except requests.RequestException as e:
        st.error(f"팀 시즌 성적을 불러오지 못했습니다: {e}")
        return None


@st.cache_data(ttl=300)
def get_recent_five_results(team_id):
    """응원팀의 최근 종료 경기 5개 결과 조회"""

    try:
        today = date.today()

        response = requests.get(
            f"{API_BASE_URL}/api/v1/fixtures",
            params={
                "date_from": (today - timedelta(days=62)).isoformat(),
                "date_to": today.isoformat(),
                "team_id": team_id
            },
            timeout=15
        )

        response.raise_for_status()
        data = response.json()

        matches = []

        for day in data.get("days", []):
            for match in day.get("matches", []):

                if match.get("status") != "FINISHED":
                    continue

                if (
                    match.get("home_score") is None
                    or match.get("away_score") is None
                ):
                    continue

                matches.append(match)

        # 최신 경기순으로 정렬
        matches.sort(
            key=lambda x: x["kickoff"],
            reverse=True
        )

        # 최근 5경기 선택
        recent_matches = matches[:5]

        results = []
        points = 0

        for match in recent_matches:
            home_team_id = str(match["home_team"]["team_id"])
            away_team_id = str(match["away_team"]["team_id"])

            home_score = match["home_score"]
            away_score = match["away_score"]

            if home_team_id == str(team_id):

                if home_score > away_score:
                    result = "W"
                    points += 3

                elif home_score == away_score:
                    result = "D"
                    points += 1

                else:
                    result = "L"

            elif away_team_id == str(team_id):

                if away_score > home_score:
                    result = "W"
                    points += 3

                elif away_score == home_score:
                    result = "D"
                    points += 1

                else:
                    result = "L"

            else:
                continue

            results.append(result)

        # 왼쪽은 오래된 경기, 오른쪽은 최신 경기
        results.reverse()

        return {
            "results": results,
            "wins": results.count("W"),
            "draws": results.count("D"),
            "losses": results.count("L"),
            "count": len(results),
            "points": points
        }

    except requests.RequestException as e:
        st.error(f"최근 경기 결과를 불러오지 못했습니다: {e}")
        return None


@st.cache_data(ttl=30)
def get_live_matches():
    """EPL 현재 진행 중인 경기 조회"""

    try:
        response = requests.get(
            f"{API_BASE_URL}/api/v1/live_match_info",
            timeout=15
        )

        response.raise_for_status()
        return response.json()

    except requests.RequestException as e:
        st.error(f"실시간 경기 정보를 불러오지 못했습니다: {e}")
        return None


@st.cache_data(ttl=60)
def get_league_standings(my_team_id):
    """EPL 전체 리그 순위 조회"""

    try:
        response = requests.get(
            f"{API_BASE_URL}/api/v1/standings",
            params={"my_team_id": my_team_id},
            timeout=15
        )

        response.raise_for_status()
        data = response.json()

        rows = data.get("rows", [])

        # 순위 오름차순 정렬
        rows.sort(
            key=lambda x: x.get("position") or 999
        )

        return rows

    except requests.RequestException as e:
        st.error(f"리그 순위를 불러오지 못했습니다: {e}")
        return None


@st.cache_data(ttl=300)
def get_upcoming_fixtures(team_id):
    """응원팀의 향후 30일 예정 경기 조회"""

    try:
        today = date.today()

        response = requests.get(
            f"{API_BASE_URL}/api/v1/fixtures",
            params={
                "date_from": today.isoformat(),
                "date_to": (today + timedelta(days=30)).isoformat(),
                "team_id": team_id
            },
            timeout=15
        )

        response.raise_for_status()
        data = response.json()

        matches = []
        now = datetime.now().astimezone()

        for day in data.get("days", []):
            for match in day.get("matches", []):

                # 예정된 경기만 조회
                if match.get("status") != "SCHEDULED":
                    continue

                try:
                    kickoff = datetime.fromisoformat(match["kickoff"])
                except (ValueError, TypeError, KeyError):
                    continue

                # 이미 시작된 경기는 제외
                if kickoff < now:
                    continue

                matches.append(match)

        # 경기 시작일시가 가까운 순서로 정렬
        matches.sort(key=lambda x: x["kickoff"])

        return matches

    except requests.RequestException as e:
        st.error(f"다가오는 경기를 불러오지 못했습니다: {e}")
        return None
