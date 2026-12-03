from datetime import datetime, timezone
import unittest
from unittest.mock import patch
from .recent_form import recent_form
from . import goal_api_predict_final as goal


class RecentFormTests(unittest.TestCase):
    def test_latest_five_deduplication_and_team_perspective(self):
        def game(day, home=1, away=0, **extra):
            return dict(leagueId=goal.EPL_ID, matchStatus='FINISHED', matchDate=f'2026-11-{day:02d}', homeTeamName='Tottenham Hotspur',awayTeamName='Fulham',homeTeamFtScore=home,awayTeamFtScore=away, **extra)
        games=[game(20),game(29,0,2),game(24,0,0),game(23,3,1),game(25,2,1),game(28,1,1)]
        invalid=game(30);invalid['matchStatus']='LIVE'
        cup=game(30);cup['leagueId']='cup'
        no_score=game(30);no_score['homeTeamFtScore']=None
        with patch.object(goal,'_get_page',return_value={'data':games+[games[1],invalid,cup,no_score,game(30,-1,0)],'pagination':{'hasMore':False}}):
            stats=recent_form('test',{'Tottenham','Fulham'},datetime(2026,12,3,tzinfo=timezone.utc))
        self.assertEqual(stats['Tottenham']['form'],'승 무 승 무 패')
        self.assertEqual(stats['Fulham']['form'],'패 무 패 무 승')
        self.assertEqual(stats['Tottenham']['goals'],'1.20')
        self.assertEqual(stats['Tottenham']['conceded'],'1.00')
        self.assertEqual(stats['Tottenham']['recentMatchCount'],5)

    def test_pagination_fewer_matches_and_missing_team(self):
        row={'leagueId':goal.EPL_ID,'matchStatus':'FINISHED','matchDate':'2026-12-01','homeTeamName':'Arsenal','awayTeamName':'Chelsea','homeTeamFtScore':'0','awayTeamFtScore':'0'}
        with patch.object(goal,'_get_page',side_effect=[{'data':[row],'pagination':{'hasMore':True}},{'data':[],'pagination':{'hasMore':False}}]) as api:
            stats=recent_form('test',{'Arsenal','Chelsea','Missing'},datetime(2026,12,3,tzinfo=timezone.utc))
        self.assertEqual(api.call_args.args[-1],50)
        self.assertEqual(stats['Arsenal']['recentMatchCount'],1)
        self.assertEqual(stats['Arsenal']['goals'],'0.00')
        self.assertEqual(stats['Missing']['form'],'—')
        self.assertEqual(stats['Missing']['goals'],'—')

if __name__=='__main__':
    unittest.main()
