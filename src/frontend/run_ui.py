"""Run the team Streamlit UI from the project root."""
import os
from pathlib import Path
import subprocess
import sys

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[2]  # 프로젝트 루트
    env = os.environ.copy()
    env['PYTHONPATH'] = os.pathsep.join([str(root), str(root / 'src/frontend'), env.get('PYTHONPATH', '')])
    raise SystemExit(subprocess.call([
        sys.executable, '-m', 'streamlit', 'run', str(root / 'src/frontend/app.py'),
        '--server.port', '8501',
    ], cwd=root, env=env))
