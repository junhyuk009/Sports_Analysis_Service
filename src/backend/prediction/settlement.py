"""Settle finished fixtures using the points fixed when the vote was saved."""
from pathlib import Path

SQL = (Path(__file__).resolve().parents[1] / 'database/sql/settle_prediction_points.sql').read_text(encoding='utf-8')

def settle_finished(conn):
    # Caller owns the transaction: prediction and payment either both commit or roll back.
    return conn.execute(SQL).rowcount
