"""Reuse deterministic predictions only while the exact loaded model is unchanged."""
from collections import OrderedDict
from threading import RLock
import json
from .predictor import predict

_lock=RLock()
_cache=OrderedDict()

def cached_predict(bundle,home,away,date,player_context=None):
    key=(id(bundle),home,away,date,json.dumps(player_context,sort_keys=True))
    with _lock:
        entry=_cache.get(key)
        if entry and entry[0] is bundle:
            _cache.move_to_end(key)
            return entry[1]
        result=predict(bundle,home,away,date,player_context)
        _cache[key]=(bundle,result)
        while len(_cache)>128:
            _cache.popitem(last=False)
        return result
