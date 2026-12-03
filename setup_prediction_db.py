"""Add the prediction voting column without removing existing records."""
import os
from pathlib import Path
from dotenv import load_dotenv
import psycopg

if __name__ == '__main__':
    root = Path(__file__).resolve().parent
    load_dotenv(root / '.env')
    url = os.getenv('DATABASE_URL')
    if not url:
        raise SystemExit('.env에 DATABASE_URL을 설정해주세요.')
    sql = root / 'src/backend/database/sql/add_prediction_expected_points.sql'
    with psycopg.connect(url, connect_timeout=10, sslmode='require') as conn:
        conn.execute(sql.read_text(encoding='utf-8'))
    print('예상 포인트 저장 컬럼 준비 완료. 기존 데이터는 유지됩니다.')
