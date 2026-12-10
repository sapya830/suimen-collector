"""補正モデル(市場logit初期値)に舟券太郎由来特徴量を足したときの効果。学習2017-2023 / 検証2024-2025-11。"""
import numpy as np,lightgbm as lgb,gc,json
OD='/mnt/c/Users/saqya/suimen-collector/analysis/archive/resid_data/'
def P(*a): print(*a,flush=True)
FEAT=open(OD+'feat.txt').read().split('\n'); NEW=open(OD+'feat_new.txt').read().split('\n')
Z={k:[] for k in ['X','F','y','d','ok','OW','PW','QW','O3','P3']}
for yy in range(2017,2026):
    z=np.load(OD+f'y{yy}.npz'); f=np.load(OD+f'f{yy}.npz')
    for k in Z:
        if k=='F': Z[k].append(f['X'])
        elif k in ('O3','P3'): Z[k].append(z[k] if yy>=2024 else np.zeros((len(z['d']),0),'float32'))
        else: Z[k].append(z[k])
O3=np.concatenate([a for a in Z.pop('O3') if a.shape[1]]); P3=np.concatenate([a for a in Z.pop('P3') if a.shape[1]])
Z={k:np.concatenate(v) for k,v in Z.items()}
X=np.concatenate([Z.pop('X'),Z.pop('F')],1).astype('float32'); ALLF=FEAT+NEW
y,d,ok,OW,PW,QW=[Z[k] for k in ['y','d','ok','OW','PW','QW']]; del Z; gc.collect()
N=len(d); va=d>=20240101; perb=np.repeat(va,6); okb=np.repeat(ok,6); P('races',N,'valid',int((ok&va).sum()))
init=X[:,ALLF.index('logit_q')].astype('float64')
BASE=[c for c in FEAT if c!='logit_q']
GN=['t_in','t_out','alert_in','alert_out','alert_both','beat_in','beat_all','sum_in']
GB=['in_tst','in_ast','in_tst_diff','blocker']
GR=['r_res','r_n','r_res_tk','r_n_tk','r_res_al','r_n_al','r_res_cc','r_n_cc','r_react']
win=np.argmax(PW>0,1); m=ok&va; vi=np.where(m)[0]
COMBO3=[(a,b,c) for a in range(6) for b in range(6) for c in range(6) if len({a,b,c})==3]
def harv(p):
    out=np.empty((p.shape[0],120),'float64')
    for j,(a,b,c) in enumerate(COMBO3): out[:,j]=p[:,a]*p[:,b]/(1-p[:,a])*p[:,c]/(1-p[:,a]-p[:,b])
    return out
o3=O3[(ok&va)[d>=20240101]]; p3=P3[(ok&va)[d>=20240101]]
q3=np.where(np.isfinite(o3),1/o3,0); q3=q3/q3.sum(1,keepdims=True)
qv=QW[vi].astype('float64'); hq=np.maximum(harv(qv),1e-12)
res={}
def run(name,cols):
    idx=[ALLF.index(c) for c in cols]; tr=np.where(okb&~perb)[0]
    ds=lgb.Dataset(X[np.ix_(tr,idx)],y[tr],init_score=init[tr],free_raw_data=True,feature_name=cols,categorical_feature=['jcd'] if 'jcd' in cols else [])
    b=lgb.train(dict(objective='binary',learning_rate=0.05,num_leaves=31,min_data_in_leaf=1000,feature_fraction=0.8,bagging_fraction=0.8,bagging_freq=1,lambda_l2=10,verbose=-1,num_threads=4,max_bin=63),ds,500)
    del ds; gc.collect(); vb=np.where(np.repeat(m,6))[0]; Xv=X[np.ix_(vb,idx)]; raw=b.predict(Xv,raw_score=True)+init[np.repeat(m,6)]
    p=1/(1+np.exp(-raw)); p=p.reshape(-1,6); p/=p.sum(1,keepdims=True)
    ll=-np.log(np.clip(p[np.arange(len(vi)),win[vi]],1e-9,1)).mean(); llq=-np.log(qv[np.arange(len(vi)),win[vi]]).mean()
    out={'ll_mkt':round(float(llq),5),'ll':round(float(ll),5)}
    ow=OW[vi]; pw=PW[vi]; ev=p*ow
    for th in [1.0,1.1,1.2]:
        s=(ow>=1.5)&(ow<30)&(ev>=th); out[f'win_ev{th}']=(int(s.sum()),round(float(pw[s].sum()/100/max(s.sum(),1)),3))
    p3m=q3*harv(p)/hq; p3m/=p3m.sum(1,keepdims=True); ev3=p3m*o3
    for lo,hi in [(3,30),(30,100)]:
        for th in [1.1,1.3,1.5]:
            s=(o3>=lo)&(o3<hi)&(ev3>=th); out[f'3t_{lo}-{hi}_ev{th}']=(int(s.sum()),round(float(p3[s].sum()/100/max(s.sum(),1)),3))
    imp=dict(zip(cols,b.feature_importance('gain'))); out['imp_new']={c:round(float(imp[c])) for c in cols if c in NEW}
    res[name]=out; P(name,json.dumps(out,ensure_ascii=False)); gc.collect()
run('BASE',BASE)
run('BASE+隣艇展示差',BASE+GN)
run('BASE+ブロッカー',BASE+GB)
run('BASE+選手別残差',BASE+GR)
run('BASE+全部',BASE+GN+GB+GR)
json.dump(res,open('/mnt/c/Users/saqya/suimen-collector/analysis/archive/ablate_funaken.json','w'),ensure_ascii=False,indent=1)
P('DONE')
