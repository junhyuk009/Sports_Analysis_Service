import unittest
from unittest.mock import patch, AsyncMock
import pandas as pd
from src.backend.logic import league_logic
from src.backend.routers.prediction_ui_router import ui_data


class SharedStandingsTests(unittest.IsolatedAsyncioTestCase):
    @patch.object(league_logic,'get_fixtures',new_callable=AsyncMock)
    async def test_league_and_prediction_share_one_request(self, fixtures):
        ranking=[{'teamId':'spurs','teamName':'Tottenham Hotspur','overallLeaguePosition':'11','overallLeagueW':'5','overallLeagueD':'3','overallLeagueL':'4'}]
        history=pd.DataFrame([{'home_team':'Tottenham','away_team':'Fulham','date':pd.Timestamp('2026-11-23')}])
        with patch.dict(league_logic._standings_cache,{},clear=True),patch.object(league_logic.goal_service,'rank_team',new=AsyncMock(return_value=ranking)) as request,patch.object(league_logic.db,'select_teams',return_value=[]),patch('src.backend.routers.prediction_ui_router.db_data',return_value=([],[],{})),patch('src.backend.routers.prediction_ui_router.bundle',return_value={'history':history}),patch('src.backend.routers.prediction_ui_router.goal._get_page',side_effect=AssertionError('No separate prediction standings cache')):
            await league_logic.get_standings()
            data=await ui_data()
            await ui_data()
            await league_logic.get_standings()
            self.assertEqual(request.await_count,1)
            team=next(t for t in data['teams'] if t['modelName']=='Tottenham')
            self.assertEqual(team['rank'],11)
            self.assertEqual(team['record'],{'won':5,'drawn':3,'lost':4})

if __name__=='__main__':
    unittest.main()
