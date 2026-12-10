"""アーカイブ全期間(2017-03〜2025-11)の選手別 実際-市場 残差を集計し、suimen(2026-07〜)検証用に保存。"""
import sqlite3,numpy as np,pandas as pd,os
OD='/mnt/c/Users/saqya/suimen-collector/analysis/archive/resid_data/'
C=sqlite3.connect('file:'+os.path.expanduser('~/fb/features_base.db')+'?mode=ro',uri=True)
NEW=open(OD+'feat_new.txt').read().split('\n'); ia=NEW.index('alert_in')
parts=[]
for yy in range(2017,2026):
    z=np.load(OD+f'y{yy}.npz'); f=np.load(OD+f'f{yy}.npz')['X']; rk=z['race_key']; N=len(rk)
    B=pd.read_sql(f"select race_key,lane,reg,tenji_time,tenji_course from boats where race_key>={rk.min()} and race_key<={rk.max()}",C)
    B=B[B.race_key.isin(set(rk))].sort_values(['race_key','lane']).reset_index(drop=True)
    B['crs']=B.tenji_course.fillna(B.lane).clip(1,6).astype(int)
    B['trank']=B.groupby('race_key').tenji_time.rank(method='min')
    B['alert']=f[:,ia]; B['e']=z['y'].astype(float)-np.nan_to_num(z['QW'].reshape(-1).astype(float)); B['ok']=np.repeat(z['ok'],6)
    parts.append(B[B.ok][['reg','crs','trank','alert','e']]); print(yy,flush=True)
D=pd.concat(parts)
g=lambda df,k: df.groupby(k).e.agg(['sum','size'])
r=g(D,'reg').rename(columns={'sum':'res','size':'n'})
r=r.join(g(D[D.trank<=1],'reg').rename(columns={'sum':'res_tk','size':'n_tk'})).join(g(D[D.alert==1],'reg').rename(columns={'sum':'res_al','size':'n_al'})).fillna(0)
r.to_csv(OD+'racer_stats.csv')
g(D,['reg','crs']).rename(columns={'sum':'res','size':'n'}).to_csv(OD+'racer_course_stats.csv')
print('DONE',len(r))
