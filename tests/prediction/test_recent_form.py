from datetime import datetime, timezone
import unittest
from unittest.mock import patch
from src.backend.logic.prediction.recent_form import recent_form
from src.backend.services import goal_predict_service as goal

class RecentFormTests(unittest.TestCase):
    def test_latest_detail_replaces_oldest_and_deduplicates(self):
        def game(day,hg,ag,status='FINISHED'):
            return dict(id=str(day),leagueId=goal.EPL_ID,matchStatus=status,matchDate=f'2026-11-{day:02d}',homeTeamName='Hull',awayTeamName='Bournemouth',homeTeamFtScore=hg,awayTeamFtScore=ag)
        games=[game(20,1,0),game(23,1,0),game(24,0,0),game(25,0,2),game(28,2,0),game(29,1,1),game(30,0,0,'LIVE')]
        lookup={r['id']:r for r in games}
        candidates=[(r['id'],datetime.fromisoformat(r['matchDate']).replace(tzinfo=timezone.utc),'Hull City','AFC Bournemouth') for r in games]
        with patch('src.backend.logic.prediction.recent_form.fixture_detail',side_effect=lambda key,mid:lookup[mid]) as detail,patch.object(goal,'_get_page',side_effect=AssertionError('No league result calls')):
            stats=recent_form('test',{'Hull','Bournemouth'},datetime(2026,12,3,tzinfo=timezone.utc),candidates+candidates)
        self.assertEqual(stats['Hull']['form'],'승 무 패 승 무')
        self.assertEqual(stats['Hull']['recentMatchCount'],5)
        self.assertTrue(stats['Hull']['recentMatches'][-1]['date'].startswith('2026-11-29'))
        self.assertEqual(stats['Hull']['goals'],'0.80')
        self.assertEqual(stats['Bournemouth']['goals'],'0.60')
        self.assertEqual(len(detail.call_args_list),6)

    def test_missing_score_not_draw(self):
        row={'leagueId':goal.EPL_ID,'matchStatus':'FINISHED','matchDate':'2026-12-01','homeTeamName':'Arsenal','awayTeamName':'Chelsea','homeTeamFtScore':None,'awayTeamFtScore':'0'}
        candidates=[('missing',datetime(2026,12,1,tzinfo=timezone.utc),'Arsenal','Chelsea')]
        with patch('src.backend.logic.prediction.recent_form.fixture_detail',return_value=row):
            stats=recent_form('test',{'Arsenal'},datetime(2026,12,3,tzinfo=timezone.utc),candidates)
        self.assertEqual(stats['Arsenal']['recentMatchCount'],0)
        self.assertEqual(stats['Arsenal']['goals'],'—')

if __name__=='__main__':
    unittest.main()
