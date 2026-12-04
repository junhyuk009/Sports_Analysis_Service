"""Postgres integration test using temporary tables, never production payment rows.

Set TEST_DATABASE_URL to run. No expected_points column is created.
"""
import os
from pathlib import Path
import unittest
from uuid import uuid4
from unittest.mock import patch
import psycopg
from src.backend.repositories.prediction_repository import settle_finished
from src.backend.schemas.prediction_schema import Vote
from src.backend.routers.prediction_vote_router import store_vote


@unittest.skipUnless(os.getenv('TEST_DATABASE_URL'), 'Set TEST_DATABASE_URL for Postgres integration tests')
class VotingSettlementTest(unittest.TestCase):
    def test_saved_points_and_atomic_payment(self):
        sql_dir = Path(__file__).resolve().parents[2] / 'src/backend/database/sql'
        with psycopg.connect(os.environ['TEST_DATABASE_URL'], connect_timeout=10) as conn:
            with conn.transaction(force_rollback=True):
                for table in ('users', 'matches', 'predictions', 'point_history'):
                    sql = (sql_dir / f'create_{table}.sql').read_text(encoding='utf-8')
                    conn.execute(sql.replace(f'CREATE TABLE IF NOT EXISTS {table}', f'CREATE TEMP TABLE {table}'))
                user = str(uuid4())
                conn.execute('INSERT INTO users(user_id,username,nickname,password_hash) VALUES(%s,%s,%s,%s)', (user,user,user,'test'))
                for mid in ('win', 'lose', 'draw', 'pending', 'unknown'):
                    conn.execute("INSERT INTO matches(match_id,match_datetime,status) VALUES(%s,CURRENT_TIMESTAMP+INTERVAL '1 day','SCHEDULED')", (mid,))
                    conn.execute("INSERT INTO predictions(user_id,match_external_id,home_team_name,away_team_name,match_datetime,predicted_result,points_earned) VALUES(%s,%s,'Arsenal','Chelsea',CURRENT_TIMESTAMP+INTERVAL '1 day',%s,%s)", (user,mid,'DRAW' if mid=='draw' else 'HOME_WIN',0 if mid=='unknown' else 37))

                # Vote change updates both choice and its fixed points.
                # store_vote joins teams; use an isolated minimal temporary teams table.
                conn.execute('CREATE TEMP TABLE teams(team_id varchar PRIMARY KEY,team_name_en varchar)')
                conn.execute("INSERT INTO teams VALUES('h','Arsenal'),('a','Chelsea')")
                conn.execute("UPDATE matches SET home_team_id='h',away_team_id='a'")
                with patch('src.backend.routers.prediction_vote_router.bundle'), patch('src.backend.routers.prediction_vote_router.predict', return_value={'points':{'home_win':37,'draw':28,'away_win':22}}):
                    store_vote(conn,user,Vote(match_id='pending',result='DRAW'))
                self.assertEqual(conn.execute("SELECT predicted_result,points_earned FROM predictions WHERE match_external_id='pending'").fetchone(), ('DRAW',28))

                conn.execute("UPDATE matches SET status='FINISHED',result=CASE WHEN match_id='lose' THEN 'AWAY_WIN' WHEN match_id='draw' THEN 'DRAW' ELSE 'HOME_WIN' END WHERE match_id<>'pending'")
                # Payment insert failure must also roll back the prediction update.
                conn.execute('ALTER TABLE point_history ADD CONSTRAINT test_reject CHECK(amount<0)')
                with self.assertRaises(psycopg.errors.CheckViolation):
                    with conn.transaction():
                        settle_finished(conn)
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM predictions WHERE is_settled').fetchone()[0],0)
                conn.execute('ALTER TABLE point_history DROP CONSTRAINT test_reject')

                with patch('src.backend.routers.prediction_vote_router.predict', side_effect=AssertionError('Settlement must not call model')):
                    settle_finished(conn)
                    settle_finished(conn)
                results={m:(p,s) for m,p,s in conn.execute('SELECT match_external_id,points_earned,is_settled FROM predictions')}
                self.assertEqual(results['win'],(37,True))
                self.assertEqual(results['draw'],(37,True))
                self.assertEqual(results['lose'],(0,True))
                self.assertEqual(results['pending'],(28,False))
                self.assertEqual(results['unknown'],(0,False))
                self.assertEqual(conn.execute('SELECT COUNT(*),SUM(amount) FROM point_history').fetchone(),(2,74))

if __name__ == '__main__':
    unittest.main()
