"""Step2b: 3連単の組み合わせ単位モデル（オッズ100倍未満）。市場確率q60を初期値に、オッズ変化・直前情報・pre/補正モデルで残差学習。月次WF。"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd, lightgbm as lgb
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ml.features import parse_st
from ml.trifecta import COMBOS
OUT=Path("analysis/wf")
z=np.load(OUT/"boards.npz",allow_pickle=True); z2=np.load(OUT/"boards2.npz",allow_pickle=True)
rid=z["rid"].astype(int); dates=z["dates"].astype(str); O=z["O60"]; win=z["win"]; amt=z["amt"]; N=len(rid)
pa=np.array([int(c[0])-1 for c in COMBOS]); pb=np.array([int(c[2])-1 for c in COMBOS]); pc=np.array([int(c[4])-1 for c in COMBOS])
def mkt(X):
    q=np.where(np.isnan(X)|(X<=0),0,1/X); s=q.sum(1,keepdims=True); s[s==0]=np.nan; return q/s
q60=mkt(O); q5=mkt(z2["O5"]); q15=mkt(z2["O15"]); q0=mkt(z2["O0"])
m60=np.stack([q60[:,pa==l].sum(1) for l in range(6)],1)
A=np.load(OUT/"adj_C_+before.npy"); radj=np.log(A/m60)
P=pd.read_parquet(OUT/"wf_preds.parquet"); Pw=P.pivot(index="race_id",columns="lane",values="p").reindex(rid).to_numpy()
be=pd.read_parquet(OUT/"before_entry.parquet"); be["st"]=be.ex_st.map(lambda s: parse_st(s)[0])
def piv(c): return be.pivot(index="race_id",columns="lane",values=c).reindex(rid).reindex(columns=range(1,7)).to_numpy().astype(float)
EX=piv("exhibition"); ST=piv("st")
exr=np.argsort(np.argsort(np.nan_to_num(EX,nan=9),1),1).astype(float); exd=EX-np.nanmin(EX,1,keepdims=True)
std=ST-np.nanmin(ST,1,keepdims=True)
eps=1e-7; L=np.log
hit=np.zeros_like(O,bool); hit[np.arange(N)[win>=0],win[win>=0]]=True
mask=(O<100)&~np.isnan(O)&(win>=0)[:,None]&~np.isnan(A).any(1)[:,None]
ri,ci=np.where(mask)
def g(M,pos): return M[ri,pos[ci]]
F=pd.DataFrame({
 "lq60":L(q60[ri,ci]+eps),"lodds":L(O[ri,ci]),
 "d0":L(q60[ri,ci]+eps)-L(q0[ri,ci]+eps),"d5":L(q60[ri,ci]+eps)-L(q5[ri,ci]+eps),"d15":L(q60[ri,ci]+eps)-L(q15[ri,ci]+eps),
 "la":pa[ci],"lb":pb[ci],"lc":pc[ci],
 "radj_a":g(radj,pa),"radj_b":g(radj,pb),"radj_c":g(radj,pc),
 "pm_a":L(g(Pw,pa)+eps)-L(g(m60,pa)+eps),"pm_b":L(g(Pw,pb)+eps)-L(g(m60,pb)+eps),"pm_c":L(g(Pw,pc)+eps)-L(g(m60,pc)+eps),
 "exr_a":g(exr,pa),"exr_b":g(exr,pb),"exr_c":g(exr,pc),"exd_a":g(exd,pa),"exd_b":g(exd,pb),"exd_c":g(exd,pc),
 "std_a":g(std,pa),"std_b":g(std,pb),"std_c":g(std,pc),
}).astype("float32")
y=hit[ri,ci].astype(int); mon=np.array([d[:7] for d in dates])[ri]
init=np.clip(q60[ri,ci],1e-5,0.9); init=L(init/(1-init))
feats=list(F.columns); months=sorted(set(mon))
params=dict(objective="binary",learning_rate=0.03,num_leaves=31,min_data_in_leaf=2000,feature_fraction=0.8,bagging_fraction=0.7,bagging_freq=1,lambda_l2=20,verbose=-1)
padj=np.full(len(y),np.nan); iters={}
for m in months[2:]:  # 7月はAが無い/8月は学習のみ
    h=(mon<m)&~np.isnan(F.radj_a.values); t=mon==m
    hm=sorted(set(mon[h])); va=h&(mon==hm[-1]); tr=h&~va
    dtr=lgb.Dataset(F[tr],y[tr],init_score=init[tr]); dva=lgb.Dataset(F[va],y[va],init_score=init[va],reference=dtr)
    b=lgb.train(params,dtr,3000,valid_sets=[dva],callbacks=[lgb.early_stopping(150,verbose=False)])
    padj[t]=1/(1+np.exp(-(b.predict(F[t],raw_score=True,num_iteration=b.best_iteration)+init[t]))); iters[m]=b.best_iteration
    print(m,b.best_iteration,flush=True)
ok=~np.isnan(padj)
ll_m=-(y*L(q60[ri,ci]+eps)+(1-y)*L(1-q60[ri,ci]+eps))[ok].mean(); ll_a=-(y*L(padj+eps)+(1-y)*L(1-padj+eps))[ok].mean()
ev=padj*O[ri,ci]; od=O[ri,ci]; R=np.where(y==1,amt[ri],0)
res={"iters":iters,"logloss_market":float(ll_m),"logloss_adj":float(ll_a),"bins":[],"rules":[]}
for cap in [10,30,100]:
    for lo,hi in [(0,0.7),(0.7,0.8),(0.8,0.9),(0.9,1.0),(1.0,1.1),(1.1,99)]:
        s=ok&(ev>=lo)&(ev<hi)&(od<cap)
        if s.sum()<30: continue
        bm={mm: round(float(R[s&(mon==mm)].sum()/max(1,(s&(mon==mm)).sum()*100)),3) for mm in months[2:]}
        res["bins"].append({"cap":cap,"ev":[lo,hi],"bets":int(s.sum()),"roi":round(float(R[s].sum()/(s.sum()*100)),4),"by_month":bm})
        print(cap,lo,hi,int(s.sum()),round(float(R[s].sum()/(s.sum()*100)),4),bm,flush=True)
for cap in [10,20,30,50,100]:
    for t_ in [0.95,1.0,1.05,1.1,1.2]:
        s=ok&(ev>t_)&(od<cap)
        if s.sum()<30: continue
        races=ri[s]; S=pd.Series(100.0,index=np.arange(s.sum())).groupby(races).sum(); Rr=pd.Series(R[s]).groupby(races).sum()
        rng=np.random.default_rng(0); u=S.index.to_numpy(); bs=[]
        for _ in range(500):
            j=rng.choice(len(u),len(u)); bs.append(Rr.values[j].sum()/S.values[j].sum())
        dd=pd.DataFrame({"d":dates[races],"p":R[s]-100}).sort_values("d",kind="stable").p.cumsum().to_numpy(); mdd=float((np.maximum.accumulate(np.r_[0,dd])-np.r_[0,dd]).max())
        res["rules"].append({"cap":cap,"ev_t":t_,"bets":int(s.sum()),"races":int(len(u)),"roi":round(float(R[s].sum()/(s.sum()*100)),4),
            "ci95":[round(float(np.percentile(bs,2.5)),3),round(float(np.percentile(bs,97.5)),3)],"hit_rate_bet":round(float(y[s].mean()),4),"mdd_yen":int(mdd),
            "by_month":{mm: round(float(R[s&(mon==mm)].sum()/max(1,(s&(mon==mm)).sum()*100)),3) for mm in months[2:]}})
        print("rule",res["rules"][-1],flush=True)
(OUT/"step2_combo.json").write_text(json.dumps(res,ensure_ascii=False,indent=1),encoding="utf-8"); print("DONE",ll_m,ll_a)
