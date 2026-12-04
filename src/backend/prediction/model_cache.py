"""Share one model per file across requests; reload only on file replacement."""
from pathlib import Path
from threading import RLock
import joblib

_lock = RLock()
_models = {}

def load_model(path):
    path = Path(path).resolve()
    with _lock:
        for _ in range(3):
            stat = path.stat()
            version = (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size)
            cached = _models.get(path)
            if cached and cached[0] == version:
                return cached[1]
            model = joblib.load(path)
            after = path.stat()
            if version == (after.st_mtime_ns, after.st_ctime_ns, after.st_size):
                _models[path] = (version, model)
                return model
        raise RuntimeError('Model file changed repeatedly while loading')

def clear_models():
    with _lock:
        _models.clear()
