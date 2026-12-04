"""Streamlit 로그인 사용자를 예측 화면(iframe)에 전달하는 서명 토큰."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from fastapi import HTTPException
from src.backend.core.prediction_settings import PROJECT_ROOT

ROOT=PROJECT_ROOT

def session_secret():
    configured=os.getenv('VOTE_SESSION_SECRET')
    if configured:return configured.encode()
    path=ROOT/'.vote_session_secret'
    try:
        with path.open('xb') as f:f.write(secrets.token_bytes(32))
    except FileExistsError:pass
    return path.read_bytes()

def issue_ticket(user_id):
    payload=base64.urlsafe_b64encode(json.dumps({'user_id':str(user_id),'expires':int(time.time())+1800}).encode()).decode()
    signature=hmac.new(session_secret(),payload.encode(),hashlib.sha256).hexdigest()
    return payload+'.'+signature

def identify(authorization):
    try:
        token=authorization.removeprefix('Bearer ')
        payload,signature=token.split('.')
        if not hmac.compare_digest(signature,hmac.new(session_secret(),payload.encode(),hashlib.sha256).hexdigest()):raise ValueError()
        data=json.loads(base64.urlsafe_b64decode(payload))
        if data['expires']<=time.time():raise ValueError()
        from uuid import UUID
        return str(UUID(data['user_id']))
    except (AttributeError,ValueError,KeyError,TypeError):
        raise HTTPException(401,'로그인 후 투표해주세요. 로그인 상태가 만료되었다면 페이지를 새로고침해주세요.')
