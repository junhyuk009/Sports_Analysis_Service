from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import joblib
from src.backend.logic.prediction.model_cache import load_model, clear_models

class ModelCacheTests(unittest.TestCase):
    def tearDown(self):
        clear_models()

    def test_reuse_reload_and_missing_file(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'model.joblib'
            joblib.dump({'version':1},path)
            with patch('src.backend.logic.prediction.model_cache.joblib.load',wraps=joblib.load) as loader:
                first=load_model(path)
                self.assertIs(first,load_model(path))
                self.assertEqual(loader.call_count,1)
                replacement=Path(tmp)/'new.joblib'
                joblib.dump({'version':2,'extra':'changed'},replacement)
                replacement.replace(path)
                self.assertEqual(load_model(path)['version'],2)
                self.assertEqual(loader.call_count,2)
                path.unlink()
                with self.assertRaises(FileNotFoundError):load_model(path)

    def test_concurrent_requests_load_once(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'model.joblib'
            joblib.dump({'version':1},path)
            with patch('src.backend.logic.prediction.model_cache.joblib.load',wraps=joblib.load) as loader:
                with ThreadPoolExecutor(max_workers=6) as pool:
                    results=list(pool.map(lambda _:load_model(path),range(12)))
                self.assertTrue(all(result is results[0] for result in results))
                self.assertEqual(loader.call_count,1)

if __name__=='__main__':unittest.main()
