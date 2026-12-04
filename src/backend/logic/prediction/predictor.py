"""경기 결과가 아닌, 경기 시작 이전의 기록만 사용하는 EPL 예측기."""
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP
import argparse
import json
from collections import defaultdict, deque

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, log_loss
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parent
COLUMNS = ['date', 'home_team', 'away_team', 'home_goals', 'away_goals']
CONTEXT = ['injured_count', 'suspended_count', 'missing_regular_starters', 'returning_starters']
OPTIONAL = ['home_xg', 'away_xg'] + [f'{side}_{key}' for side in ['home', 'away'] for key in CONTEXT] + ['known_at']
FEATURES = [f'{side}_{name}' for side in ['home', 'away'] for name in
            ['recent_points', 'goals_for', 'goals_against', 'matches_7d', 'rest_days', 'elo', 'clean_sheet_rate', 'failed_to_score_rate', 'recent_xg', 'recent_xga', *CONTEXT]]
ALIASES = dict(zip(['Date', 'HomeTeam', 'AwayTeam', 'FTHG', 'FTAG'], COLUMNS))
ELO_FEATURES = ['elo_gap', 'elo_expected_home']
BASE_FEATURES = FEATURES.copy()
FEATURES = FEATURES + ELO_FEATURES
CLASSES = ['A', 'D', 'H']


def load_data(path):
    files = sorted(Path(path).glob('*.csv')) if Path(path).is_dir() else [Path(path)]
    if not files:
        raise ValueError('CSV 파일이 없습니다.')
    frames = []
    for file in files:
        frame = pd.read_csv(file).rename(columns=ALIASES)
        missing = set(COLUMNS) - set(frame.columns)
        if missing:
            raise ValueError(f'{file.name}: 필수 열 누락: {sorted(missing)}')
        frames.append(frame.reindex(columns=COLUMNS + OPTIONAL))
    df = pd.concat(frames, ignore_index=True)
    # ISO 또는 football-data의 일/월/년 형식. 완료되지 않은 경기는 자동 제외하지 않음.
    df['date'] = df['date'].map(lambda v: pd.to_datetime(v, dayfirst=not str(v)[:4].isdigit(), utc=True, errors='raise'))
    if df[COLUMNS].isna().any().any():
        raise ValueError('날짜, 팀명, 점수에 빈 값이 있습니다. 완료 경기만 입력하세요.')
    for col in ['home_team', 'away_team']:
        df[col] = df[col].astype(str).str.strip()
        if df[col].eq('').any():
            raise ValueError('빈 팀명은 사용할 수 없습니다.')
    for col in ['home_goals', 'away_goals']:
        df[col] = pd.to_numeric(df[col], errors='raise')
        if ((df[col] < 0) | (df[col] % 1 != 0) | ~np.isfinite(df[col])).any():
            raise ValueError('점수는 0 이상의 정수여야 합니다.')
    if df.home_team.eq(df.away_team).any():
        raise ValueError('홈팀과 원정팀이 같습니다.')
    keys = ['date', 'home_team', 'away_team']
    if df.duplicated(keys).any():
        raise ValueError('중복 경기가 있습니다. 겹치는 CSV를 정리하세요.')
    df = validate_optional(df)
    return df.sort_values(keys).reset_index(drop=True)


def validate_optional(df):
    df = df.copy()
    for col in OPTIONAL:
        if col == 'known_at':
            continue
        if col not in df:
            df[col] = np.nan
        df[col] = pd.to_numeric(df[col], errors='raise')
        values = df[col].dropna()
        if ((values < 0) | ~np.isfinite(values)).any():
            raise ValueError(f'{col}: finite nonnegative values required')
        if col not in ['home_xg', 'away_xg'] and (values % 1 != 0).any():
            raise ValueError(f'{col}: integer counts required')
        if ('starters' in col) and (values > 11).any():
            raise ValueError(f'{col}: maximum 11 starters')
    context_cols = [f'{side}_{key}' for side in ['home', 'away'] for key in CONTEXT]
    supplied = df[context_cols].notna().any(axis=1)
    if supplied.any():
        known = pd.to_datetime(df.get('known_at', pd.Series(pd.NaT, index=df.index)), utc=True, errors='raise')
        if (known[supplied].isna() | (known[supplied] >= df.loc[supplied, 'date'])).any():
            raise ValueError('known_at must be earlier than match date/time for player information')
    return df


def load_schedule(path):
    df = pd.read_csv(path).rename(columns=ALIASES)
    keys = ['date', 'home_team', 'away_team']
    if not set(keys).issubset(df.columns):
        raise ValueError('Schedule requires date, home_team, away_team')
    df = df[keys].copy()
    if df.isna().any().any():
        raise ValueError('Schedule contains missing values')
    df['date'] = df.date.map(lambda v: pd.to_datetime(v, dayfirst=not str(v)[:4].isdigit(), utc=True, errors='raise')).dt.normalize()
    for col in keys[1:]:
        df[col] = df[col].astype(str).str.strip()
        if df[col].eq('').any():
            raise ValueError('Empty team name')
    if df.home_team.eq(df.away_team).any():
        raise ValueError('Home and away teams must differ')
    return df.drop_duplicates(keys).reset_index(drop=True)


def build_features(history, fixtures=None, schedule=None):
    """같은 날짜는 모두 업데이트 전에 예측: 당일 다른 경기 결과도 누출하지 않음."""
    form = defaultdict(lambda: deque(maxlen=5))
    xg_form = defaultdict(lambda: deque(maxlen=5))
    played = defaultdict(list)
    elo = defaultdict(lambda: 1500.0)
    last = {}
    records = []
    requests = history if fixtures is None else fixtures
    events = []
    calendar = history[['date', 'home_team', 'away_team']].copy()
    if schedule is not None:
        calendar = pd.concat([calendar, schedule[['date', 'home_team', 'away_team']]], ignore_index=True)
    calendar['date'] = calendar.date.dt.normalize()
    calendar = calendar.drop_duplicates(['date', 'home_team', 'away_team'])
    for i, row in calendar.iterrows():
        events.append((row['date'], 'calendar', i, row))
    for i, row in history.iterrows():
        events.append((row['date'].normalize(), 'history', i, row))
    if fixtures is not None:
        for i, row in fixtures.iterrows():
            events.append((row['date'].normalize(), 'fixture', i, row))
    events.sort(key=lambda e: e[0])
    from itertools import groupby
    for day, group in groupby(events, key=lambda e: e[0]):
        batch = list(group)
        for _, kind, i, row in batch:
            if (fixtures is None and kind == 'history') or kind == 'fixture':
                values = []
                for side, team in [('home', row['home_team']), ('away', row['away_team'])]:
                    recent = np.array(form[team], dtype=float)
                    values.extend([*(recent.mean(axis=0)[:3] if len(recent) else [1, 1.3, 1.3]),
                                   sum(0 < (day-d).days <= 7 for d in played[team]),
                                   min((day-last[team]).days, 60) if team in last else 7, elo[team],
                                   *(recent.mean(axis=0)[3:] if len(recent) else [np.nan, np.nan]),
                                   *[float(np.mean([v[j] for v in xg_form[team] if pd.notna(v[j])])) if any(pd.notna(v[j]) for v in xg_form[team]) else np.nan for j in [0, 1]],
                                   *[row.get(f'{side}_{key}', np.nan) for key in CONTEXT]])
                records.append((i, values))
        for _, kind, _, row in batch:
            if kind == 'calendar':
                for team in [row['home_team'], row['away_team']]:
                    played[team].append(day)
                    last[team] = day
            if kind != 'history':
                continue
            h, a = row['home_team'], row['away_team']
            hg, ag = row['home_goals'], row['away_goals']
            result = 1 if hg > ag else 0 if hg < ag else .5
            delta = 20 * (result - 1/(1+10**((elo[a]-elo[h]-60)/400)))
            elo[h] += delta
            elo[a] -= delta
            for team, gf, ga, xf, xa in [(h, hg, ag, row.get('home_xg', np.nan), row.get('away_xg', np.nan)), (a, ag, hg, row.get('away_xg', np.nan), row.get('home_xg', np.nan))]:
                form[team].append([3 if gf > ga else 1 if gf == ga else 0, gf, ga, float(ga == 0), float(gf == 0)])
                xg_form[team].append([xf, xa])
    records.sort(key=lambda r: r[0])
    frame = pd.DataFrame([r[1] for r in records], columns=BASE_FEATURES, index=requests.index)
    frame['elo_gap'] = frame.home_elo - frame.away_elo + 60
    frame['elo_expected_home'] = 1 / (1 + 10 ** (-frame.elo_gap / 400))
    return frame


def target(df):
    return np.where(df.home_goals > df.away_goals, 'H', np.where(df.home_goals < df.away_goals, 'A', 'D'))


def models():
    return {'logistic_regression': make_pipeline(SimpleImputer(strategy='constant', fill_value=0, add_indicator=True, keep_empty_features=True), StandardScaler(), LogisticRegression(max_iter=2000, random_state=42)),
            'random_forest': make_pipeline(SimpleImputer(strategy='constant', fill_value=0, add_indicator=True, keep_empty_features=True), RandomForestClassifier(n_estimators=250, max_depth=8, min_samples_leaf=5, random_state=42, n_jobs=-1))}


def scores(y, probabilities, classes):
    prediction = np.asarray(classes)[probabilities.argmax(axis=1)]
    return {'accuracy': float(accuracy_score(y, prediction)),
            'macro_f1': float(f1_score(y, prediction, labels=CLASSES, average='macro', zero_division=0)),
            'log_loss': float(log_loss(y, probabilities, labels=classes))}


def train(csv, output, schedule_csv=None):
    df = load_data(csv)
    schedule = load_schedule(schedule_csv) if schedule_csv else None
    days = df.date.dt.normalize().drop_duplicates().tolist()
    if len(df) < 60 or len(days) < 15:
        raise ValueError('학습에는 최소 60경기, 15개 경기일이 필요합니다. 여러 시즌 사용을 권장합니다.')
    validation_end = df.iloc[int(len(df)*.8)].date.normalize()
    training_days = [d for d in days if d < validation_end]
    train_end = training_days[int(len(training_days)*.8)]
    masks = [df.date.dt.normalize() < train_end,
             (df.date.dt.normalize() >= train_end) & (df.date.dt.normalize() < validation_end),
             df.date.dt.normalize() >= validation_end]
    x, y = build_features(df, schedule=schedule), target(df)
    if set(y[masks[0]]) != set(CLASSES):
        raise ValueError('학습 구간에 홈승·무승부·원정승이 모두 있어야 합니다.')
    # 평가 구간을 보지 않고, 최초 학습 구간에 실제 기록이 있는 특징만 사용.
    active_features = x.columns[x.loc[masks[0]].notna().any()].tolist()
    excluded_features = [name for name in FEATURES if name not in active_features]
    x = x[active_features]
    candidates = models()
    report = {'evaluation': '시간순 60% 학습 / 20% 검증 / 20% 최종 테스트. 같은 날짜 분리 금지. 이전 경기 결과를 순차 반영.',
              'splits': {name: {'matches': int(mask.sum()), 'from': str(df.loc[mask, 'date'].min()), 'to': str(df.loc[mask, 'date'].max())}
                         for name, mask in zip(['train', 'validation', 'test'], masks)}, 'validation': {}}
    report['splits']['selection_fit'] = report['splits']['train'].copy()
    outer_train = masks[0] | masks[1]
    report['splits']['train'] = {'matches': int(outer_train.sum()), 'from': str(df.loc[outer_train, 'date'].min()), 'to': str(df.loc[outer_train, 'date'].max())}
    report['evaluation'] = 'Chronological 80% training / 20% test; model selection uses an internal chronological holdout within training only. Dates stay together.'
    report['schedule_scope'] = 'supplemental_calendar' if schedule is not None else 'league_only'
    report['schedule_note'] = 'Calendar coverage depends on supplied data; postponed/cancelled fixtures must be excluded.'
    report['optional_data_rows'] = {col: int(df[col].notna().sum()) for col in OPTIONAL if col != 'known_at'}
    report['active_features'] = active_features
    report['excluded_features'] = excluded_features
    for name, model in candidates.items():
        model.fit(x[masks[0]], y[masks[0]])
        report['validation'][name] = scores(y[masks[1]], model.predict_proba(x[masks[1]]), model.classes_)
    selected = min(candidates, key=lambda n: report['validation'][n]['log_loss'])
    # 테스트 성능으로 모델을 고르지 않음. 선택 후 과거 80%로 재학습.
    model = candidates[selected]
    past = masks[0] | masks[1]
    model.fit(x[past], y[past])
    report['selected_model'] = selected
    report['test'] = scores(y[masks[2]], model.predict_proba(x[masks[2]]), model.classes_)
    frequencies = np.array([(y[past] == c).mean() for c in CLASSES])
    report['test_baseline'] = scores(y[masks[2]], np.tile(frequencies, (int(masks[2].sum()), 1)), CLASSES)
    # 배포 모델은 평가가 끝난 후 전체 이력으로 재학습.
    model.fit(x, y)
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    joblib.dump({'model': model, 'schedule': schedule, 'history': df, 'features': active_features, 'report': report}, out/'model.joblib')
    (out/'metrics.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    x.assign(date=df.date, home_team=df.home_team, away_team=df.away_team, result=y).to_csv(out/'features.csv', index=False)
    return report


def outcome_display(probabilities):
    """포인트 = 10 / 원본 확률. 0 확률은 역수가 없어 None 반환."""
    keys = ['home_win', 'draw', 'away_win']
    percentages = {key: round(float(probabilities[key])*100, 2) for key in keys}
    points = {key: int(Decimal(str(10 / float(probabilities[key]))).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) if float(probabilities[key]) > 0 else None for key in keys}
    return {'percentages': percentages, 'points': points}


def predict(bundle, home_team, away_team, date, player_context=None):
    day = pd.to_datetime(date, utc=True, errors='raise').normalize()
    if home_team == away_team:
        raise ValueError('서로 다른 두 팀을 선택하세요.')
    if not bundle.get('features') or any(name not in FEATURES for name in bundle['features']):
        raise ValueError('Model feature schema changed. Retrain the model first.')
    history = bundle['history']
    # 전체 이력으로 학습한 배포 모델의 과거 경기 역예측 금지.
    if day <= history.date.max().normalize():
        raise ValueError('예측일은 학습 데이터의 마지막 경기일 이후여야 합니다.')
    known = set(history.home_team) | set(history.away_team)
    unknown = {home_team, away_team} - known
    if unknown:
        raise ValueError('학습 데이터에 없는 팀: ' + ', '.join(sorted(unknown)))
    fixtures = pd.DataFrame([{'date': day, 'home_team': home_team, 'away_team': away_team}])
    if player_context:
        for key, value in player_context.items():
            if key not in OPTIONAL or key in ['home_xg', 'away_xg']:
                raise ValueError(f'Unsupported pre-match field: {key}')
            fixtures[key] = value
        fixtures = validate_optional(fixtures)
    probs = bundle['model'].predict_proba(build_features(history, fixtures, schedule=bundle.get('schedule'))[bundle['features']])[0]
    values = dict(zip(bundle['model'].classes_, map(float, probs)))
    probabilities = {'home_win': values['H'], 'draw': values['D'], 'away_win': values['A']}
    labels = {'H': '홈승', 'D': '무승부', 'A': '원정승'}
    return {'home_team': home_team, 'away_team': away_team, 'date': str(day.date()),
            'missing_player_context': not bool(player_context),
            'prediction': labels[max(values, key=values.get)],
            'probabilities': probabilities,
            **outcome_display(probabilities),
            'model': bundle['report']['selected_model'], 'history_through': str(history.date.max().date()),
            'schedule_scope': bundle['report'].get('schedule_scope', 'league_only')}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='EPL 데이터 학습 및 승부 예측')
    commands = parser.add_subparsers(dest='command', required=True)
    t = commands.add_parser('train'); t.add_argument('--csv', required=True); t.add_argument('--output', default=str(ROOT/'artifacts'))
    t.add_argument('--schedule', help='CSV of played matches in all competitions')
    p = commands.add_parser('predict'); p.add_argument('--home', required=True); p.add_argument('--away', required=True); p.add_argument('--date', required=True); p.add_argument('--model', default=str(ROOT/'artifacts/model.joblib'))
    p.add_argument('--context', help='Pre-match player context JSON file')
    args = parser.parse_args()
    try:
        result = train(args.csv, args.output, args.schedule) if args.command == 'train' else predict(joblib.load(args.model), args.home, args.away, args.date, json.loads(Path(args.context).read_text(encoding='utf-8')) if args.context else None)
        print(json.dumps(result, ensure_ascii=True, indent=2))
    except (ValueError, FileNotFoundError) as exc:
        parser.exit(1, str(exc) + '\n')
