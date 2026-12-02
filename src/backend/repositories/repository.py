# repository.py
# DB 조회

from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from src.backend.database.connection import db_connection, sql_text

# 454878

def utc_datetime(match: dict) -> datetime:
    match_date = match.get('matchDate')
    match_time = match.get('matchTime')

    if not match_date or not match_time:
        raise ValueError('경기 날짜 또는 시간이 없습니다')

    kst_datetime = datetime.strptime(
        f'{match_date} {match_time}',
        '%Y-%m-%d %H:%M'
        ).replace(tzinfo=ZoneInfo('Asia/Seoul'))

    return kst_datetime.astimezone(timezone.utc)

# 팀 저장
async def save_teams(teams: list[dict]):
    rows = [(t['id'], t['name'], t.get('name')) for t in teams if t.get('id') and t.get('name')]
    async with db_connection() as conn:
        async with conn.cursor() as cur:
            for row in rows:
                await cur.execute(sql_text('insert_teams.sql'), row)
    return len(rows)

# 팀 조회
async def list_teams():
    async with db_connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(sql_text('get_teams.sql'))
            return await cur.fetchall()

# 경기 저장
async def save_matches(matches: list[dict]) -> int:
    rows = []
    for match in matches:
        if not match.get('id'):
            continue
        try:
            time=utc_datetime(match)
        except ValueError:
            continue
        home_score, away_score = match.get('homeTeamScore'), match.get('awayTeamScore')
        score = f'{home_score}-{away_score}'\
            if home_score is not None and away_score is not None\
            else None

        rows.append((
            match['id'], match.get('leagueId'), match.get('homeTeamId'), match.get('awayTeamId'),
            match.get('result'), score, time, match.get('matchStatus')
        ))
    async with db_connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(sql_text('insert_matches.sql'), rows)
    return len(rows)

# 경기 조회
async def list_matches():
    async with db_connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(sql_text('select_matches.sql'))
            return await cur.fetchall()

# 더빙 요청 결과 저장
async def save_dubbing(
        *,
        project_seq: int,
        media_seq: int,
        source_url: str,
        language='auto',
        target_language='ko'
):
    async with db_connection() as conn:
        async with conn.cursor() as cur:
            params = (
                project_seq,
                media_seq,
                source_url,
                language,
                target_language
            )

            for name, value in zip(
                    ['project_seq', 'media_seq', 'source_url', 'language', 'target_language'],
                    params
            ):
                print(name, repr(value), type(value))

            await cur.execute(
                sql_text('insert_dubbing.sql'),
                params
            )

    return project_seq

# 더빙 결과 저장
async def dubbing_result(project_seq: int, result_url: str):
    async with db_connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                sql_text('update_dubbing_result.sql'),
                (result_url, project_seq)
            )

            return cur.rowcount > 0

# DB에 저장된 완료 더빙 영상 조회
async def get_existing_dubbing(
    source_url: str,
    target_language: str
):
    async with db_connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(sql_text('select_dubbing.sql'))
            rows = await cur.fetchall()

    for row in rows:
        if (
            row['source_url'] == source_url
            and row['target_language'] == target_language
            and row['status'] == 'Y'
            and row['result_url']
        ):
            return row

    return None

# 선수단 조회
async def list_players_by_team(team_id: str):
    async with db_connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                sql_text('select_players_by_team.sql'),
                (team_id,)
            )
            return await cur.fetchall()
































































