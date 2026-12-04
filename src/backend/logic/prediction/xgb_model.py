from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.preprocessing import LabelEncoder
from xgboost import XGBClassifier

class LabelledXGB(ClassifierMixin, BaseEstimator):
    def __init__(self, depth=2, trees=150, rate=.03):
        self.depth, self.trees, self.rate = depth, trees, rate

    def fit(self, x, y):
        self.encoder_ = LabelEncoder().fit(y)
        self.classes_ = self.encoder_.classes_
        self.model_ = XGBClassifier(n_estimators=self.trees, max_depth=self.depth,
                                   learning_rate=self.rate, min_child_weight=8,
                                   subsample=.85, colsample_bytree=.85, reg_lambda=5,
                                   objective='multi:softprob', eval_metric='mlogloss',
                                   random_state=42, n_jobs=2)
        self.model_.fit(x, self.encoder_.transform(y))
        return self

    def predict_proba(self, x):
        return self.model_.predict_proba(x)

