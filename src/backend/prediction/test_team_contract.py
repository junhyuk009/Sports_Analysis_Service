import unittest
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
from fastapi.testclient import TestClient
from src.backend.main import app
from .team_contract import normalize_fixture


class ContractTests(unittest.TestCase):
    def test_external_id_utc_and_fixed_reward(self):
        row={'id':'goal-match-123','homeTeamId':'h','awayTeamId':'a',
             'homeTeamName':'Arsenal','awayTeamName':'Chelsea',
             'kickoffUtc':(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),
             'matchStatus':'SCHEDULED','matchLive':'0'}
        normalized=normalize_fixture(row)
        self.assertEqual(normalized['match_external_id'],'goal-match-123')
        self.assertEqual(normalized['reward_points'],10)
        self.assertFalse(normalized['is_closed'])
        row['matchStatus']='POSTPONED'
        self.assertTrue(normalize_fixture(row)['is_closed'])
        row['kickoffUtc']='bad'
        self.assertIsNone(normalize_fixture(row))

    def test_empty_two_day_period(self):
        with patch('src.backend.prediction.team_contract.api_key',return_value='test'),patch('src.backend.prediction.team_contract.fixture_window',return_value=[]):
            r=TestClient(app).get('/api/v1/prediction/matches')
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['matches'],[])
        self.assertEqual(r.json()['reward_points'],10)


if __name__=='__main__':unittest.main()
