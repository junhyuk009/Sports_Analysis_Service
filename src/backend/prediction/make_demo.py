"""실제 EPL 자료가 아닌, 동작 확인용 합성 경기 데이터 생성."""
from pathlib import Path
import numpy as np
import pandas as pd


def generate(path):
    rng = np.random.default_rng(42)
    clubs = ['Arsenal', 'Chelsea', 'Liverpool', 'Manchester City', 'Everton', 'Tottenham']
    rows = []
    for week in range(90):
        order = rng.permutation(clubs)
        for i in range(0, 6, 2):
            rows.append([str((pd.Timestamp('2023-08-01')+pd.Timedelta(days=7*week)).date()),
                         order[i], order[i+1], int(rng.poisson(1.6)), int(rng.poisson(1.2))])
    out = Path(path); out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=['date','home_team','away_team','home_goals','away_goals']).to_csv(out, index=False)
    return out


if __name__ == '__main__':
    print(generate(Path(__file__).resolve().parent/'demo_data/synthetic.csv'))
