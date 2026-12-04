"""CSV URL 또는 표준 형식의 JSON API를 로컬 CSV로 가져옵니다."""
import argparse
from io import StringIO
from pathlib import Path
import os

import pandas as pd
import requests
from .predictor import load_data

if __name__ == '__main__':
    p = argparse.ArgumentParser(description='CSV/JSON API 데이터 가져오기')
    p.add_argument('--url', required=True)
    p.add_argument('--format', choices=['csv', 'json'], default='csv')
    p.add_argument('--records-key', help='JSON 응답에서 경기 배열이 담긴 최상위 키')
    p.add_argument('--output', default='data/matches.csv')
    p.add_argument('--token-env', help='Bearer 토큰이 담긴 환경변수 이름. 토큰 자체를 입력하지 마세요.')
    args = p.parse_args()
    headers = {}
    if args.token_env:
        token = os.environ.get(args.token_env)
        if not token:
            p.error('지정한 토큰 환경변수가 비어 있습니다.')
        headers['Authorization'] = f'Bearer {token}'
    response = requests.get(args.url, headers=headers, timeout=60)
    response.raise_for_status()
    if args.format == 'csv':
        df = pd.read_csv(StringIO(response.content.decode('utf-8-sig')))
    else:
        records = response.json()
        if args.records_key:
            records = records[args.records_key]
        if not isinstance(records, list):
            p.error('경기 배열이 필요합니다. --records-key를 확인하세요.')
        df = pd.DataFrame(records)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        staged = Path(tmp)/'matches.csv'
        df.to_csv(staged, index=False)
        validated = load_data(staged)
    validated.to_csv(out, index=False)
    print(f'{len(validated)} matches saved: {out}')
