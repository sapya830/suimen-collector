import numpy as np,pandas as pd,lightgbm as lgb,json,glob,gc
ROOT='/mnt/c/Users/saqya/suimen-collector/'; OD=ROOT+'analysis/archive/resid_data/'; OUT=ROOT+'analysis/archive/resid_'
def P(*a): print(*a,flush=True)
FEAT=open(OD+'feat.txt').read().split('\n')
Z={k:[] for k in ['X','y','d','ok','OW','PW','O3','P3','QW','race_key']}
for yy in range(2017,2026):
    z=np.load(OD+f'y{yy}.npz')
    for k in Z: Z[k].append(z[k])
Z={k:np.concatenate(v) for k,v in Z.items()}
X,y,d,ok,OW,PW,O3,P3,QW=[Z[k] for k in ['X','y','d','ok','OW','PW','O3','P3','QW']]; del Z; gc.collect()
N=len(d); P('races',N,'ok',ok.sum())
per=np.where(d<20220101,'train',np.where(d<20240101,'tune','valid')); perb=np.repeat(per,6); okb=np.repeat(ok,6)
iq=FEAT.index('logit_q'); init=X[:,iq].astype('float64')
def ds(m): return lgb.Dataset(X[m],y[m],init_score=init[m],feature_name=FEAT,categorical_feature=['jcd'],free_raw_data=True)
prm=dict(objective='binary',learning_rate=0.03,num_leaves=31,min_data_in_leaf=1000,feature_fraction=0.7,bagging_fraction=0.8,bagging_freq=1,lambda_l2=10,verbose=-1,num_threads=4,max_bin=63)
bst=lgb.train(prm,ds(okb&(perb=='train')),2000,valid_sets=[ds(okb&(perb=='tune'))],callbacks=[lgb.early_stopping(100),lgb.log_evaluation(100)])
bi=bst.best_iteration; P('best_iter',bi)
def pred(model):
    raw=np.zeros(len(X))
    for i in range(0,len(X),600000): raw[i:i+600000]=model.predict(X[i:i+600000],raw_score=True)
    raw+=init; p=1/(1+np.exp(-raw)); p=p.reshape(N,6); p=p/p.sum(1,keepdims=True); p[~ok]=np.nan; return p
PA=pred(bst); bst.save_model(OUT+'modelA.txt')
bst2=lgb.train(prm,ds(okb&(perb!='valid')),max(bi,50)); PB=pred(bst2); bst2.save_model(OUT+'modelB.txt')
imp=pd.Series(bst2.feature_importance('gain'),index=FEAT).sort_values(ascending=False); imp.to_csv(OUT+'importance.csv'); P(imp.head(25).round(0).to_string())
win=np.argmax(PW>0,1)
def ll(p,m): return float(-np.log(np.clip(p[m][np.arange(m.sum()),win[m]],1e-9,1)).mean())
res={nm:{'races':int(m.sum()),'ll_market':ll(QW,m),'ll_modelA':ll(PA,m),'ll_modelB':ll(PB,m)} for nm,m in [('tune',ok&(per=='tune')),('valid',ok&(per=='valid'))]}
P(json.dumps(res)); json.dump(res,open(OUT+'metrics.json','w'))
COMBO3=[(a,b,c) for a in range(6) for b in range(6) for c in range(6) if len({a,b,c})==3]
def harv(p):
    out=np.empty((p.shape[0],120),'float32')
    for j,(a,b,c) in enumerate(COMBO3): out[:,j]=p[:,a]*p[:,b]/(1-p[:,a])*p[:,c]/(1-p[:,a]-p[:,b])
    return out
rows=[]
for mname,PMM,peri in [('A','A','tune'),('A','A','valid'),('B','B','valid')]:
    PMM=PA if PMM=='A' else PB
    m=ok&(per==peri); s0=np.where(m)[0]
    pm=PMM[s0]; ow=OW[s0]; pw=PW[s0]; o3=O3[s0]; p3=P3[s0]; qw=QW[s0].astype('float64')
    ev=pm*ow
    for lo,hi in [(1.5,3),(3,5),(5,10),(10,30),(1.5,30)]:
        for th in [1.0,1.05,1.1,1.2,1.3]:
            s=(ow>=lo)&(ow<hi)&(ev>=th); n=int(s.sum())
            if n: r=pw[s]/100; rows.append((mname,peri,'win',f'{lo}-{hi}',th,n,float(r.mean()),float(r.std()/np.sqrt(n))))
    q3=np.where(np.isfinite(o3),1/o3,0); q3=q3/q3.sum(1,keepdims=True)
    p3m=q3*harv(pm)/np.maximum(harv(qw),1e-9); p3m=p3m/p3m.sum(1,keepdims=True); ev3=p3m*o3
    for lo,hi in [(3,10),(10,30),(3,30),(30,100)]:
        for th in [1.0,1.05,1.1,1.2,1.3,1.5]:
            s=(o3>=lo)&(o3<hi)&(ev3>=th); n=int(s.sum())
            if n: r=p3[s]/100; rows.append((mname,peri,'3t',f'{lo}-{hi}',th,n,float(r.mean()),float(r.std()/np.sqrt(n))))
    del q3,p3m,ev3; gc.collect()
T=pd.DataFrame(rows,columns=['model','period','bet','band','ev_th','bets','roi','se']); T.to_csv(OUT+'ev.csv',index=False)
pd.set_option('display.width',200); pd.set_option('display.max_rows',300); P(T.round(3).to_string())
np.savez_compressed(OUT+'preds.npz',d=d,PA=PA.astype('float32'),PB=PB.astype('float32'))
P('DONE')
