"""모든 선택은 학습 80% 내부 검증에서만 수행. 마지막 20%는 비교 보고용."""
from pathlib import Path
import json
import argparse
import joblib
import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.preprocessing import LabelEncoder
from xgboost import XGBClassifier
from .predictor import load_data, build_features, target, models, scores, CLASSES, ELO_FEATURES, ROOT


from .xgb_model import LabelledXGB


def compare(csv, output):
    df = load_data(csv)
    x, y = build_features(df), target(df)
    boundary = df.iloc[int(len(df)*.8)].date.normalize()
    outer = df.date.dt.normalize() < boundary
    days = df.loc[outer, 'date'].dt.normalize().drop_duplicates().tolist()
    inner_boundary = days[int(len(days)*.8)]
    fit = df.date.dt.normalize() < inner_boundary
    val = outer & ~fit
    test = ~outer
    if set(y[fit]) != set(CLASSES):
        raise ValueError('Training requires all three outcomes')
    active = x.columns[x.loc[fit].notna().any()].tolist()
    base = [c for c in active if c not in ELO_FEATURES]
    candidates = {}
    for name, model in models().items():
        candidates[name] = (model, base, name)
    for name, model in models().items():
        candidates[name+'_elo'] = (model, active, 'elo_improved')
    for depth in [2, 3]:
        for trees in [100, 250]:
            candidates[f'xgboost_d{depth}_n{trees}'] = (LabelledXGB(depth, trees), active, 'xgboost')
    rows = {}
    for name, (model, columns, stage) in candidates.items():
        model.fit(x.loc[fit, columns], y[fit])
        rows[name] = {'stage': stage, 'validation': scores(y[val], model.predict_proba(x.loc[val, columns]), model.classes_)}
    selected = min(rows, key=lambda k: rows[k]['validation']['log_loss'])
    # 검증으로 설정을 고정한 뒤 모든 후보의 테스트 값을 산출.
    for name, (model, columns, _) in candidates.items():
        model.fit(x.loc[outer, columns], y[outer])
        rows[name]['test'] = scores(y[test], model.predict_proba(x.loc[test, columns]), model.classes_)
    report = {'selected_model': selected, 'selection_metric': 'validation_log_loss',
              'outcome': 'home_win/draw/away_win', 'schedule_scope': 'league_only',
              'splits': {name: {'matches': int(mask.sum()), 'from': str(df.loc[mask,'date'].min()), 'to': str(df.loc[mask,'date'].max())}
                         for name, mask in [('train',outer),('selection_fit',fit),('validation',val),('test',test)]},
              'comparison': rows, 'test': rows[selected]['test'],
              'note': 'Test season has been inspected in earlier experiments; independent new-season verification is required.'}
    model, columns, _ = candidates[selected]
    report['active_features'] = columns
    model.fit(x[columns], y)
    out = Path(output); out.mkdir(parents=True, exist_ok=True)
    joblib.dump({'model':model,'history':df,'features':columns,'schedule':None,'report':report}, out/'model.joblib')
    (out/'metrics.json').write_text(json.dumps(report, ensure_ascii=False, indent=2),encoding='utf-8')
    x[columns].assign(date=df.date, result=y).to_csv(out/'features.csv',index=False)
    print(json.dumps(report,ensure_ascii=True,indent=2))
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--csv',default=str(ROOT/'data/combined/all_matches.csv'))
    p.add_argument('--output',default=str(ROOT/'artifacts'))
    a = p.parse_args(); compare(a.csv,a.output)
