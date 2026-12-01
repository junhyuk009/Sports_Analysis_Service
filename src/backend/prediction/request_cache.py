"""요청 시 갱신하는 영구 캐시. TTL 만료 자체로는 네트워크를 호출하지 않음."""
import hashlib
import json
import sqlite3
import time
from pathlib import Path
from filelock import FileLock


class RequestCache:
    def __init__(self,path):
        self.path=Path(path)

    def get(self,key,ttl,loader):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        digest=hashlib.sha256(key.encode()).hexdigest()
        with FileLock(str(self.path)+'.lock',timeout=90):
            c=sqlite3.connect(self.path)
            try:
                c.execute('CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, saved REAL, payload TEXT)')
                c.execute('CREATE TABLE IF NOT EXISTS usage (id INTEGER PRIMARY KEY, at REAL, key TEXT)')
                row=c.execute('SELECT saved,payload FROM cache WHERE key=?',(digest,)).fetchone()
                if row and time.time()-row[0]<(ttl(json.loads(row[1])) if callable(ttl) else ttl):
                    return json.loads(row[1])
                # Count failed network attempts too.
                c.execute('INSERT INTO usage(at,key) VALUES(?,?)',(time.time(),digest));c.commit()
                payload=loader()
                c.execute('INSERT OR REPLACE INTO cache VALUES(?,?,?)',(digest,time.time(),json.dumps(payload,ensure_ascii=False)))
                c.commit()
                return payload
            finally:c.close()

    def put(self,key,payload):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with FileLock(str(self.path)+'.lock',timeout=90):
            c=sqlite3.connect(self.path)
            try:
                c.execute('CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, saved REAL, payload TEXT)')
                c.execute('INSERT OR REPLACE INTO cache VALUES(?,?,?)',(hashlib.sha256(key.encode()).hexdigest(),time.time(),json.dumps(payload)))
                c.commit()
            finally:c.close()
