"""신규 완료 경기 저장 및 기존 설정으로 재학습. 실패 시 기존 모델 유지."""
from pathlib import Path
import json
import os
import shutil
import tempfile
import threading

import joblib
import pandas as pd
from sklearn.base import clone
from filelock import FileLock
from .predictor import build_features, target, scores

LOCK = threading.RLock()


def update_model(root, combined):
    root = Path(root)
    with LOCK, FileLock(str(root/'artifacts/update.lock'), timeout=180):
        model_path = root/'artifacts/model.joblib'
        bundle = joblib.load(model_path)
        keys = ['date','home_team','away_team']
        old = bundle['history']
        # 다른 요청에서 추가한 결과도 함께 유지.
        merged = pd.concat([old,combined],ignore_index=True)
        for _, group in merged[merged.duplicated(keys,keep=False)].groupby(keys):
            if len(group[['home_goals','away_goals']].drop_duplicates())>1:
                raise ValueError('기존 경기와 신규 경기의 점수가 일치하지 않습니다.')
        merged = merged.drop_duplicates(keys).sort_values(keys).reset_index(drop=True)
        added = len(merged)-len(old)
        if added<=0:
            return {'updated':False,'new_matches':0,'history_through':str(old.date.max().date())}
        features = bundle['features']
        x = build_features(merged,schedule=bundle.get('schedule'))[features]
        y = target(merged)
        cutoff = merged.iloc[int(len(merged)*.8)].date.normalize()
        train = merged.date.dt.normalize()<cutoff
        model = clone(bundle['model'])
        model.fit(x[train],y[train])
        metrics = scores(y[~train],model.predict_proba(x[~train]),model.classes_)
        model.fit(x,y)
        report = dict(bundle['report'])
        report.update({'test':metrics,'active_features':features,
                       'splits':{'train':{'matches':int(train.sum()),'to':str(merged.loc[train,'date'].max())},
                                 'test':{'matches':int((~train).sum()),'from':str(cutoff),'to':str(merged.date.max())}},
                       'last_update':pd.Timestamp.now(tz='UTC').isoformat(),
                       'update_method':'New finished EPL results; same estimator settings; chronological 80:20 evaluation then full refit',
                       'previous_test':bundle['report'].get('test')})
        new_bundle = {**bundle,'model':model,'history':merged,'report':report}
        csv_path = root/'data/combined/all_matches.csv'
        raw = pd.read_csv(csv_path,low_memory=False)
        fresh = merged.merge(old[keys],on=keys,how='left',indicator=True)
        fresh = fresh[fresh['_merge']=='left_only'][keys+['home_goals','away_goals']].copy()
        fresh = fresh.rename(columns={'date':'Date','home_team':'HomeTeam','away_team':'AwayTeam','home_goals':'FTHG','away_goals':'FTAG'})
        fresh['Date']=fresh.Date.dt.strftime('%Y-%m-%d')
        fresh['FTR']=['H' if h>a else 'A' if h<a else 'D' for h,a in zip(fresh.FTHG,fresh.FTAG)]
        fresh['source_file']='GOAL_API'
        data = pd.concat([raw,fresh],ignore_index=True).sort_values(['Date','HomeTeam','AwayTeam'])
        with tempfile.TemporaryDirectory(dir=root) as temporary:
            stage=Path(temporary)
            data.to_csv(stage/'all_matches.csv',index=False,encoding='utf-8-sig')
            joblib.dump(new_bundle,stage/'model.joblib')
            (stage/'metrics.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            x.assign(date=merged.date,home_team=merged.home_team,away_team=merged.away_team,result=y).to_csv(stage/'features.csv',index=False)
            # 파일 생성·학습이 모두 성공한 뒤 교체. 직전 모델을 복구용으로 보관.
            shutil.copy2(model_path,model_path.with_name('model.previous.joblib'))
            os.replace(stage/'all_matches.csv',csv_path)
            for filename in ['metrics.json','features.csv','model.joblib']:
                os.replace(stage/filename,root/'artifacts'/filename)
        return {'updated':True,'new_matches':added,'history_through':str(merged.date.max().date()),'test':metrics}
