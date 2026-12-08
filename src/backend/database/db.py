
import os
from pathlib import Path
import pandas as pd
import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

# project2 폴더 경로
ROOT_DIR = Path(__file__).resolve().parents[3]

# project2/.env 불러오기
load_dotenv(ROOT_DIR / ".env")

# DB 접속 주소
DATABASE_URL = os.getenv("DATABASE_URL")

# SQL 파일 폴더
SQL_DIR = Path(__file__).resolve().parent / "sql"


def execute_sql(filename):
    """SQL 파일 실행"""

    if not DATABASE_URL:
        raise ValueError("DATABASE_URL을 확인해주세요.")

    sql_path = SQL_DIR / filename

    with open(sql_path, "r", encoding="utf-8") as file:
        sql = file.read()

    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute(sql)

    print(f"{filename} 실행 완료")


def initialize_db():
    """전체 테이블 생성"""

    if not DATABASE_URL:
        raise ValueError("DATABASE_URL을 확인해주세요.")

    # execute_sql("create_users.sql")
    # execute_sql("create_teams.sql")
    # execute_sql("create_players.sql")
    # execute_sql("create_predictions.sql")
    # execute_sql("create_point_history.sql")
    # execute_sql("create_matches.sql")
    # execute_sql("create_dubbing.sql")
    # execute_sql("create_search_history.sql")
    # execute_sql("create_indexes.sql")
    # execute_sql("create_match_player_stats.sql")  # [추가] 경기별 선수 기록
    # execute_sql("create_team_cheer_info.sql")
    execute_sql('create_comments.sql')  # [추가] 댓글 기록
    # execute_sql("insert_team_cheer_info.sql")

    print("모든 DB 테이블 생성 완료!")


def save_teams(teams):
    """API에서 가져온 팀 정보를 DB에 저장"""

    if not DATABASE_URL:
        raise ValueError("DATABASE_URL을 확인해주세요.")

    if not teams:
        print("저장할 팀 데이터가 없습니다.")
        return

    # 팀 저장 SQL 읽기
    sql_path = SQL_DIR / "insert_teams.sql"

    with open(sql_path, "r", encoding="utf-8") as file:
        sql = file.read()

    save_count = 0

    # DB 연결 및 팀 데이터 저장
    with psycopg.connect(DATABASE_URL) as conn:

        for team in teams:

            # API 응답에서 팀 정보 가져오기
            team_id = team.get("id")
            team_name_en = team.get("name")
            image = team.get("badge")

            # 필수 데이터 확인
            if not team_id or not team_name_en:
                print(f"팀 데이터 누락으로 저장 제외: {team}")
                continue

            # SQL 실행
            conn.execute(
                sql,
                (
                    str(team_id),
                    team_name_en,
                    image
                )
            )

            save_count += 1

    print(f"팀 데이터 {save_count}개 저장 완료!")


def save_players():
    """CSV 선수 데이터를 DB에 저장"""

    if not DATABASE_URL:
        raise ValueError("DATABASE_URL을 확인해주세요.")

    # CSV 파일 경로
    csv_path = Path(__file__).parent / "epl_players.csv"

    if not csv_path.exists():
        raise FileNotFoundError(f"CSV 파일을 찾을 수 없습니다: {csv_path}")

    # CSV 읽기
    df = pd.read_csv(csv_path, encoding="utf-8-sig")

    # 필요한 컬럼 확인
    required_columns = [
        "id", "team", "team_ko", "player_en", "player_ko",
        "birth_year", "age", "country", "height_cm",
        "number", "position"
    ]

    for column in required_columns:
        if column not in df.columns:
            raise ValueError(f"CSV에 '{column}' 컬럼이 없습니다.")

    # SQL 파일 읽기
    sql_path = SQL_DIR / "insert_players.sql"

    with open(sql_path, "r", encoding="utf-8") as file:
        sql = file.read()

    save_count = 0

    def clean_text(value):
        if pd.isna(value) or str(value).strip() == "":
            return None
        return str(value).strip()

    def clean_int(value):
        if pd.isna(value) or str(value).strip() == "":
            return None
        return int(value)

    with psycopg.connect(DATABASE_URL) as conn:
        for _, row in df.iterrows():

            params = (
                int(row["id"]),
                clean_text(row["team"]),
                clean_text(row["team_ko"]),
                clean_text(row["player_en"]),
                clean_text(row["player_ko"]),
                clean_int(row["birth_year"]),
                clean_int(row["age"]),
                clean_text(row["country"]),
                clean_int(row["height_cm"]),
                clean_int(row["number"]),
                clean_text(row["position"])
            )

            result = conn.execute(sql, params)

            if result.rowcount == 1:
                save_count += 1

    print(f"선수 데이터 {save_count}개 저장 완료!")


def _get_database_url():
    """DATABASE_URL 확인"""

    database_url = DATABASE_URL or os.getenv("DATABASE_URL")

    if not database_url:
        raise ValueError("DATABASE_URL을 확인해주세요.")

    return database_url


def _read_sql(filename):
    """sql 폴더의 SQL 파일 읽기"""

    with open(SQL_DIR / filename, "r", encoding="utf-8") as file:
        return file.read()


def select_teams():
    """
    팀 목록 조회 (get_teams.sql)
    return: [{"team_id", "team_name_en", "team_name_ko", "image"}, ...]
    """

    with psycopg.connect(
        _get_database_url(),
        row_factory=dict_row
    ) as conn:
        return conn.execute(
            _read_sql("get_teams.sql")
        ).fetchall()


def select_matches():
    """
    저장된 경기 전체 조회 (select_matches.sql)
    EPL 한 시즌은 380경기라 전체를 읽고 기간/팀 필터는 파이썬에서 한다.
    return: [{"match_id", "league_id", "home_team_id", ..., "match_datetime", "status"}, ...]
    """

    with psycopg.connect(
        _get_database_url(),
        row_factory=dict_row
    ) as conn:
        return conn.execute(
            _read_sql("select_matches.sql")
        ).fetchall()


def save_matches(matches):
    """
    경기 일정/결과 저장 (insert_matches.sql - 있으면 갱신)
    matches: league_logic.convert_match() 결과 리스트
    """

    if not matches:
        return 0

    sql = _read_sql("insert_matches.sql")

    with psycopg.connect(_get_database_url()) as conn:
        with conn.cursor() as cur:
            cur.executemany(
                sql,
                [
                    (
                        match["match_id"],
                        match["league_id"],
                        match["home_team_id"],
                        match["away_team_id"],
                        match["result"],
                        match["score"],
                        match["match_datetime"],
                        match["status"],
                    )
                    for match in matches
                ]
            )

        from src.backend.repositories.prediction_repository import settle_finished
        settle_finished(conn)

    return len(matches)

def select_players_for_ranking():
    """
    [추가] 득점/도움 순위용 선수 정보 (get_players_for_ranking.sql)
    return: [{"api_player_id", "api_player_name", "player_en", "player_ko", "team", "team_id", "team_ko", "position", "image_url"}, ...]
    """
    with psycopg.connect(_get_database_url(), row_factory=dict_row) as conn:
        return conn.execute(_read_sql("get_players_for_ranking.sql")).fetchall()


if __name__ == "__main__":
    initialize_db()
    # save_players()
