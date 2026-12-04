"""승부 예측 DB 처리: 종료 경기 정산 (투표 시 저장한 포인트 그대로 지급)."""
from pathlib import Path

SQL = (Path(__file__).resolve().parents[1] / 'database/sql/settle_prediction_points.sql').read_text(encoding='utf-8')

def settle_finished(conn):
    # Caller owns the transaction: prediction and payment either both commit or roll back.
    return conn.execute(SQL).rowcount
