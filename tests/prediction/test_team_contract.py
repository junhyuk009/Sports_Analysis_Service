import unittest
from datetime import datetime,timedelta,timezone
from unittest.mock import patch, Mock
from fastapi.testclient import TestClient
from src.backend.main import app
from src.backend.services.prediction_service import normalize_fixture, calculate


class ContractTests(unittest.TestCase):
    def test_external_id_utc_and_pending_reward(self):
        row={'id':'goal-match-123','homeTeamId':'h','awayTeamId':'a',
             'homeTeamName':'Arsenal','awayTeamName':'Chelsea',
             'kickoffUtc':(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),
             'matchStatus':'SCHEDULED','matchLive':'0'}
        normalized=normalize_fixture(row)
        self.assertEqual(normalized['match_external_id'],'goal-match-123')
        self.assertEqual(normalized['reward_points'],{'HOME_WIN':None,'DRAW':None,'AWAY_WIN':None})
        self.assertFalse(normalized['is_closed'])
        row['matchStatus']='POSTPONED'
        self.assertTrue(normalize_fixture(row)['is_closed'])
        row['kickoffUtc']='bad'
        self.assertIsNone(normalize_fixture(row))

    def test_empty_two_day_period(self):
        with patch('src.backend.services.prediction_service.api_key',return_value='test'),patch('src.backend.services.prediction_service.fixture_window',return_value=[]):
            r=TestClient(app).get('/api/v1/prediction/matches')
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['matches'],[])
        self.assertEqual(r.json()['points_policy'],'inverse_probability_half_up')
        self.assertNotIn('reward_points',r.json())

    def test_calculate_inverse_reward_without_external_requests(self):
        kickoff=datetime.now(timezone.utc)+timedelta(days=2)
        row={'id':'inverse-test','homeTeamId':'h','awayTeamId':'a',
             'homeTeamName':'Arsenal','awayTeamName':'Chelsea',
             'kickoffUtc':kickoff.isoformat(),'matchDate':kickoff.date().isoformat(),
             'matchStatus':'SCHEDULED','matchLive':'0'}
        response=Mock();response.json.return_value={'data':row}
        calculate.cache_clear()
        try:
            with patch('src.backend.services.prediction_service.requests.get',return_value=response),patch(
                'src.backend.services.prediction_service.goal.predict_with_goal_api',return_value={
                    'probabilities':{'home_win':.2,'draw':.3,'away_win':.5},'training_update':{'updated':False}}):
                result=calculate('test','inverse-test',1,1)
            self.assertEqual(result['reward_points'],{'HOME_WIN':50,'DRAW':33,'AWAY_WIN':20})
            self.assertEqual(result['percentages'],{'HOME_WIN':20,'DRAW':30,'AWAY_WIN':50})
        finally:
            calculate.cache_clear()


if __name__=='__main__':unittest.main()
