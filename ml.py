from pathlib import Path
from functools import lru_cache
from copy import deepcopy
import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error
from sklearn.model_selection import train_test_split
import joblib
ROOT=Path(__file__).parent/'models'; ROOT.mkdir(exist_ok=True)
def train():
    r=np.random.default_rng(42); n=2500; d=r.uniform(.2,20,n); s=r.uniform(10,65,n); h=r.integers(0,24,n); x=np.column_stack([d,s,h]); y=d/s*60*(1+.25*np.isin(h,[8,9,17,18,19]))+r.uniform(.2,2,n)
    a,b,c,e=train_test_split(x,y,random_state=42); m=RandomForestRegressor(n_estimators=45,random_state=42,n_jobs=1).fit(a,c); mae=float(mean_absolute_error(e,m.predict(b)))
    z=r.integers(0,6,n); hours=r.integers(0,24,n); xx=np.column_stack([z,hours]); yy=r.poisson(2+z*.4+4*np.isin(hours,[8,9,17,18,19])); f=RandomForestRegressor(n_estimators=30,random_state=42).fit(xx,yy)
    joblib.dump((m,f,mae),ROOT/'synthetic.joblib'); return m,f,mae
# Train locally to avoid incompatible serialized model versions.
M,F,MAE=train()
def predict(d,s,h): return max(.1,float(M.predict([[d,s,h]])[0]))
@lru_cache(maxsize=1)
def _forecast(): return {'eta_test_mae_minutes':round(MAE,3),'synthetic':True,'zones':[{'zone':i+1,'hour':h,'predicted':round(float(F.predict([[i,h]])[0]),1)} for i in range(6) for h in range(24)]}
def forecast(): return deepcopy(_forecast())
if __name__=='__main__': print('Synthetic ETA holdout MAE:',MAE)
