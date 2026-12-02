"""프로젝트 폴더에서 python run_backend.py 실행."""
import argparse
import os
from pathlib import Path
import uvicorn

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8064)
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parent)
    uvicorn.run('src.backend.main:app', host=args.host, port=args.port)
