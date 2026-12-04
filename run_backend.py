"""프로젝트 폴더에서 python run_backend.py 실행."""
import argparse
import os
from pathlib import Path
import uvicorn

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parent)
    loop = 'src.backend.core.event_loop:selector_loop' if os.name == 'nt' else 'auto'
    uvicorn.run('src.backend.main:app', host=args.host, port=args.port, loop=loop)
