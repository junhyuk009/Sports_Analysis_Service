"""Windows에서 psycopg 비동기 연결을 지원하는 이벤트 루프."""
import asyncio


def selector_loop():
    return asyncio.SelectorEventLoop()
