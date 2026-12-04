import tempfile
import unittest
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from src.backend.logic.prediction import model_store
from src.backend.routers import prediction_model_router as api
from src.backend.logic.prediction.make_demo import generate
from src.backend.logic.prediction.predictor import build_features, load_data, predict, train, validate_optional, outcome_display


class PredictorTests(unittest.TestCase):
    def test_percentages_and_inverse_points(self):
        result = outcome_display({'home_win': .2, 'draw': .3, 'away_win': .5})
        self.assertEqual(result['percentages'], {'home_win':20, 'draw':30, 'away_win':50})
        self.assertEqual(result['points'], {'home_win':50, 'draw':33, 'away_win':20})
        tied = outcome_display({'home_win': .2, 'draw': .2, 'away_win': .6})
        self.assertEqual(tied['points'], {'home_win':50, 'draw':50, 'away_win':17})
        zero = outcome_display({'home_win':0, 'draw':.01, 'away_win':.99})
        self.assertIsNone(zero['points']['home_win'])
        self.assertEqual(zero['points']['draw'],1000)
        self.assertEqual(outcome_display({'home_win':.8,'draw':.1,'away_win':.1})['points']['home_win'],13)
    def test_optional_features_and_leakage(self):
        df = pd.DataFrame([
            ['2025-01-01','A','B',0,0,0.8,1.2],
            ['2025-01-08','A','B',2,1,2.1,0.7],
        ], columns=['date','home_team','away_team','home_goals','away_goals','home_xg','away_xg'])
        df.date = pd.to_datetime(df.date, utc=True)
        x = build_features(df)
        self.assertEqual(x.iloc[1].home_clean_sheet_rate, 1)
        self.assertEqual(x.iloc[1].home_failed_to_score_rate, 1)
        self.assertEqual(x.iloc[1].home_recent_xg, 0.8)
        self.assertEqual(x.iloc[1].home_recent_xga, 1.2)
        changed = df.copy(); changed.loc[1, 'home_xg'] = 99
        np.testing.assert_array_equal(x, build_features(changed))
        df['home_injured_count'] = 2
        df['known_at'] = ['2024-12-31', '2025-01-07']
        valid = validate_optional(df)
        self.assertEqual(build_features(valid).iloc[1].home_injured_count, 2)
        valid.loc[1, 'known_at'] = '2025-01-09'
        with self.assertRaises(ValueError): validate_optional(valid)

    def test_no_current_or_future_result_leak(self):
        df = pd.DataFrame([
            ['2025-01-01','A','B',1,0],
            ['2025-01-01','A','C',2,1],
            ['2025-01-08','A','B',0,0],
        ], columns=['date','home_team','away_team','home_goals','away_goals'])
        df.date = pd.to_datetime(df.date, utc=True)
        original = build_features(df)
        changed = df.copy(); changed.loc[1, 'home_goals'] = 8
        np.testing.assert_array_equal(original.iloc[:2], build_features(changed).iloc[:2])
        future = df.copy(); future.loc[2, 'away_goals'] = 9
        np.testing.assert_array_equal(original, build_features(future))
        self.assertEqual(original.iloc[1].home_matches_7d, 0)
        self.assertEqual(original.iloc[2].home_matches_7d, 2)

    def test_all_competition_workload(self):
        history = pd.DataFrame([
            ['2025-01-01','A','B',1,0],
            ['2025-01-15','A','B',0,0],
        ], columns=['date','home_team','away_team','home_goals','away_goals'])
        history.date = pd.to_datetime(history.date, utc=True)
        schedule = pd.DataFrame([
            ['2025-01-01','A','B'],  # 중복 EPL 경기: 한 번만 집계
            ['2025-01-08','A','C'],  # FA컵: 7일 경계 포함
            ['2025-01-12','D','A'],  # 리그컵
            ['2025-01-14','A','E'],  # 유럽대회
            ['2025-01-15','A','F'],  # 당일 제외
            ['2025-01-16','A','G'],  # 미래 제외
        ], columns=['date','home_team','away_team'])
        schedule.date = pd.to_datetime(schedule.date, utc=True)
        x = build_features(history, schedule=schedule)
        self.assertEqual(x.iloc[1].home_matches_7d, 3)
        self.assertNotIn('home_matches_14d', x.columns)
        self.assertNotIn('away_matches_14d', x.columns)
        self.assertEqual(x.iloc[1].home_rest_days, 1)
        self.assertEqual(x.iloc[1].away_matches_7d, 0)
        self.assertEqual(x.iloc[1].home_recent_points, 3)
        self.assertNotIn('home_matches', x.columns)
        self.assertNotIn('elo_balance', x.columns)
        fixtures = history.iloc[[1]][['date','home_team','away_team']].reset_index(drop=True)
        np.testing.assert_array_equal(x.iloc[1].values, build_features(history.iloc[:1], fixtures, schedule).iloc[0].values)

    def test_training_prediction_and_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv = generate(Path(tmp)/'demo.csv')
            report = train(csv, Path(tmp)/'artifacts')
            self.assertLess(report['splits']['selection_fit']['to'], report['splits']['validation']['from'])
            self.assertLess(report['splits']['validation']['to'], report['splits']['test']['from'])
            bundle = joblib.load(Path(tmp)/'artifacts/model.joblib')
            self.assertNotIn('home_recent_xg', bundle['features'])
            self.assertNotIn('home_injured_count', bundle['features'])
            self.assertIn('home_clean_sheet_rate', bundle['features'])
            result = predict(bundle, 'Arsenal', 'Chelsea', '2027-01-01')
            self.assertAlmostEqual(sum(result['probabilities'].values()), 1)
            self.assertIn('percentages', result)
            self.assertIn('points', result)
            for args in [('Arsenal','Arsenal','2027-01-01'), ('Unknown','Chelsea','2027-01-01'), ('Arsenal','Chelsea','2023-01-01')]:
                with self.assertRaises(ValueError): predict(bundle, *args)
            old = model_store.MODEL
            try:
                model_store.MODEL = Path(tmp)/'artifacts/model.joblib'; model_store.bundle.cache_clear()
                client = TestClient(api.app)
                self.assertEqual(client.get('/teams').status_code, 200)
                self.assertEqual(client.get('/metrics').status_code, 200)
                self.assertEqual(client.post('/predict', json={'home_team':'Arsenal','away_team':'Chelsea','date':'2027-01-01'}).status_code, 200)
                self.assertEqual(client.post('/predict', json={'home_team':'Unknown','away_team':'Chelsea','date':'2027-01-01'}).status_code, 422)
                model_store.MODEL = Path(tmp)/'missing.joblib'; model_store.bundle.cache_clear()
                self.assertEqual(client.get('/teams').status_code, 503)
            finally:
                model_store.MODEL = old; model_store.bundle.cache_clear()

    def test_bad_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = generate(Path(tmp)/'demo.csv')
            df = pd.read_csv(path)
            df.loc[0, 'home_goals'] = -1
            df.to_csv(path, index=False)
            with self.assertRaises(ValueError): load_data(path)


if __name__ == '__main__':
    unittest.main()
