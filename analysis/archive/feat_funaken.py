"""舟券太郎由来の特徴量を年ごとに作成し resid_data/f{yy}.npz に保存（y{yy}.npz と同じ行順: race_key昇順×lane）。
選手別の統計は前年までのデータだけで計算（リーク防止）。"""
import sqlite3,numpy as np,pandas as pd,os,gc
ROOT='/mnt/c/Users/saqya/suimen-collector/'; OD=ROOT+'analysis/archive/resid_data/'
C=sqlite3.connect('file:'+os.path.expanduser('~/fb/features_base.db')+'?mode=ro',uri=True)
def P(*a): print(*a,flush=True)
NEW=['t_in','t_out','alert_in','alert_out','alert_both','beat_in','beat_all','sum_in','in_tst','in_ast','in_tst_diff','blocker',
     'r_res','r_n','r_res_tk','r_n_tk','r_res_al','r_n_al','r_res_cc','r_n_cc','r_react']
open(OD+'feat_new.txt','w').write('\n'.join(NEW))
K=50.0  # 平滑化
acc={}  # 選手別累積: key->(sum(y-q),n)
def lookup(keys,name):
    s=acc.get(name)
    if s is None: return np.zeros(len(keys)),np.zeros(len(keys))
    r=s.reindex(keys); return r['res'].fillna(0).values, r['n'].fillna(0).values
def add(df,keycol,name,mask):
    g=df[mask].groupby(keycol).agg(res=('e','sum'),n=('e','size'))
    acc[name]=g if name not in acc else acc[name].add(g,fill_value=0)
for yy in range(2017,2026):
    z=np.load(OD+f'y{yy}.npz'); rk=z['race_key']; N=len(rk); QW=z['QW'].reshape(-1).astype('float64'); y=z['y'].astype('float64')
    lo,hi=rk.min(),rk.max()
    B=pd.read_sql(f"select race_key,lane,reg,avg_st,tenji_time,tenji_course,tenji_st from boats where race_key>={lo} and race_key<={hi}",C)
    B=B[B.race_key.isin(set(rk))].sort_values(['race_key','lane']).reset_index(drop=True)
    assert len(B)==6*N,(yy,len(B),N)
    lane=B.lane.values.astype(int); crs=B.tenji_course.fillna(B.lane).clip(1,6).astype(int).values.copy()
    # コース重複の補正: 重複時は枠番を使う
    cm=crs.reshape(N,6); dup=np.array([len(set(r))<6 for r in cm]); cm[dup]=np.arange(1,7); crs=cm.reshape(-1)
    TT=B.tenji_time.values.astype(float).reshape(N,6); TS=B.tenji_st.values.astype(float).reshape(N,6); AS=B.avg_st.values.astype(float).reshape(N,6)
    # コース順に並べ替え
    order=np.argsort(cm,1); ri=np.arange(N)[:,None]
    Tc=TT[ri,order]; Sc=TS[ri,order]; Ac=AS[ri,order]
    pad=lambda M: np.concatenate([np.full((N,1),np.nan),M,np.full((N,1),np.nan)],1)
    Tp,Sp,Ap=pad(Tc),pad(Sc),pad(Ac)
    t_in_c=Tp[:,0:6]-Tc; t_out_c=Tp[:,2:8]-Tc   # 正=自分が速い
    in_tst_c=Sp[:,0:6]; in_ast_c=Ap[:,0:6]
    beat_in_c=np.zeros((N,6)); sum_in_c=np.zeros((N,6))
    for j in range(6):
        for k in range(j):
            dd=Tc[:,k]-Tc[:,j]; beat_in_c[:,j]+=(dd>0); sum_in_c[:,j]+=np.nan_to_num(dd)
    beat_all_c=np.stack([(Tc>Tc[:,[j]]).sum(1) for j in range(6)],1).astype(float)
    inv=np.argsort(order,1)  # コース順→枠順
    back=lambda M: M[ri,inv].reshape(-1)
    F=pd.DataFrame({'t_in':back(t_in_c),'t_out':back(t_out_c),'beat_in':back(beat_in_c),'beat_all':back(beat_all_c),'sum_in':back(sum_in_c),
                    'in_tst':back(in_tst_c),'in_ast':back(in_ast_c)})
    F.loc[np.isnan(B.tenji_time.values),['beat_in','beat_all','sum_in']]=np.nan
    F['alert_in']=(F.t_in>=0.10).astype(float); F['alert_out']=(F.t_out>=0.10).astype(float); F['alert_both']=F.alert_in*F.alert_out
    F['in_tst_diff']=F.in_tst-B.tenji_st.values
    F['blocker']=(F.alert_in==1)&((F.in_ast<=B.avg_st.values-0.02)|(F.in_tst_diff<=-0.03)); F['blocker']=F.blocker.astype(float)
    # 選手別(前年まで)
    reg=B.reg.values; trank=pd.Series(TT.reshape(-1)).groupby(np.repeat(np.arange(N),6)).rank(method='min').values
    kcc=reg.astype('int64')*10+crs
    for nm,keys in [('r',reg),('r_tk',reg),('r_al',reg),('r_cc',kcc)]:
        res,n=lookup(keys,nm); F['r_res' if nm=='r' else 'r_res_'+nm[2:]]=res/(n+K); F['r_n' if nm=='r' else 'r_n_'+nm[2:]]=n
    F['r_react']=F.r_res_tk-F.r_res
    X=F[NEW].to_numpy('float32'); np.savez(OD+f'f{yy}.npz',X=X)
    # 累積を更新（今年分）
    okb=np.repeat(z['ok'],6)&np.isfinite(QW)
    D=pd.DataFrame({'reg':reg,'kcc':kcc,'e':y-np.nan_to_num(QW)})
    add(D,'reg','r',okb); add(D,'reg','r_tk',okb&(trank<=1)); add(D,'reg','r_al',okb&(F.alert_in.values==1)); add(D,'kcc','r_cc',okb)
    P(yy,N,'alert_in',int(F.alert_in.sum()),'blocker',int(F.blocker.sum())); del B,F,X,D; gc.collect()
P('DONE')
