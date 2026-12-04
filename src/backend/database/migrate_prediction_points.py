"""Optional migration for votes saved by the previous version; no new columns.

실행(프로젝트 루트): python -m src.backend.database.migrate_prediction_points
"""
import os
from pathlib import Path
from dotenv import load_dotenv
import psycopg

def migrate(conn):
    exists = conn.execute("""SELECT 1 FROM information_schema.columns
        WHERE table_schema=current_schema() AND table_name='predictions'
        AND column_name='expected_points'""").fetchone()
    if not exists:
        return 0
    return conn.execute("""UPDATE predictions SET points_earned=expected_points
        WHERE is_settled=FALSE AND points_earned=0 AND expected_points>0""").rowcount

if __name__ == '__main__':
    load_dotenv(Path(__file__).resolve().parents[3] / '.env')  # 프로젝트 루트 .env
    url = os.getenv('DATABASE_URL')
    if not url:
        raise SystemExit('DATABASE_URL을 설정해주세요.')
    with psycopg.connect(url, connect_timeout=10) as conn:
        count = migrate(conn)
    print(f'기존 투표 점수 {count}건 이전 완료. 실제 지급은 하지 않았습니다.')
