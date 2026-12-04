import unittest
from unittest.mock import patch
from src.backend.logic.prediction.prediction_cache import cached_predict,_cache

class PredictionCacheTests(unittest.TestCase):
    def test_same_game_reused_new_model_recomputed(self):
        _cache.clear()
        model={};new_model={}
        with patch('src.backend.logic.prediction.prediction_cache.predict',return_value={'points':{}}) as compute:
            cached_predict(model,'A','B','2026-12-05')
            cached_predict(model,'A','B','2026-12-05')
            self.assertEqual(compute.call_count,1)
            cached_predict(new_model,'A','B','2026-12-05')
            cached_predict(new_model,'A','B','2026-12-06')
            cached_predict(new_model,'A','B','2026-12-06',{'home_injured_count':1})
            self.assertEqual(compute.call_count,4)
        _cache.clear()
