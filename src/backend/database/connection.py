# connection.py
# DB 연결

from pathlib import Path
from contextlib import asynccontextmanager
import psycopg
from psycopg.rows import dict_row
from src.backend.core.config import DATABASE_URL

SQL_DIR = Path(__file__).resolve().parent / 'sql'

def sql_text(filename: str) -> str:
    if Path(filename).name != filename or not filename.endswith('.sql'):
        raise ValueError('sql 파일이 아닙니다')
    return (SQL_DIR / filename).read_text(encoding='utf-8')

@asynccontextmanager
async def db_connection():
    if not DATABASE_URL:
        raise ValueError('DATABASE_URL을 설정해주세요')
    async with await psycopg.AsyncConnection.connect(DATABASE_URL, row_factory=dict_row) as conn:
        yield conn

async def init_db():
    filenames = [
        'create_users.sql', 'create_teams.sql', 'create_players.sql',
        'create_matches.sql', 'create_dubbing.sql',
        'create_predictions.sql', 'create_point_history.sql',
        'create_search_history.sql', 'create_indexes.sql',
        'create_match_player_stats.sql'  # [추가] 경기별 선수 기록
    ]
    async with db_connection() as conn:
        async with conn.cursor() as cur:
            for filename in filenames:
                await cur.execute(sql_text(filename))
    return filenames
































































