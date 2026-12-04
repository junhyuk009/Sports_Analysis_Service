from datetime import datetime
from unittest import TestCase
from unittest.mock import patch
from src.backend.routers import prediction_ui_router as ui

class MonthlyRankingTests(TestCase):
    def test_december_boundary_and_real_payment_query(self):
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):return cls(2026,12,5,12,tzinfo=tz)
        with patch.object(ui,'datetime',Clock),patch('src.backend.database.db._get_database_url',return_value='test'),patch.object(ui.psycopg,'connect') as connect:
            conn=connect.return_value.__enter__.return_value
            conn.execute.return_value.fetchall.return_value=[('player',1234)]
            result=ui.monthly_ranking()
            sql,(start,end)=conn.execute.call_args.args
            self.assertIn('point_history',sql)
            self.assertIn('created_at >=',sql)
            self.assertIn('created_at <',sql)
            self.assertEqual((start.year,start.month,start.day),(2026,12,1))
            self.assertEqual((end.year,end.month,end.day),(2027,1,1))
            self.assertEqual(str(start.tzinfo),'Asia/Seoul')
            self.assertEqual(result,{'month':'2026-12','ranking':[['player','1,234']]})
