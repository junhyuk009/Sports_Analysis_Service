"""프로젝트 폴더에서 python run_backend.py 실행."""
import argparse
import os
import sys
from pathlib import Path
import uvicorn

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]  # 프로젝트 루트
    os.chdir(root)
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    loop = 'src.backend.core.event_loop:selector_loop' if os.name == 'nt' else 'auto'
    uvicorn.run('src.backend.main:app', host=args.host, port=args.port, loop=loop)
