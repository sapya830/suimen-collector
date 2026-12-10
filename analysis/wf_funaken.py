"""Step2(舟券太郎特徴量版): 市場確率(締切60秒前の3連単オッズ)を土台に、オッズ変化・直前情報・モデルで1着確率を補正。
月次ウォークフォワード(学習=その月より前のオッズ保存レース)。3連単はEV>t かつ オッズ<上限 を各100円。"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd, lightgbm as lgb
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ml.features import parse_st
from ml.trifecta import COMBOS
OUT = Path("analysis/wf")
z = np.load(OUT/"boards.npz", allow_pickle=True); z2 = np.load(OUT/"boards2.npz", allow_pickle=True)
rid=z["rid"].astype(int); dates=z["dates"].astype(str); O60=z["O60"]; win=z["win"]; amt=z["amt"]
O5, O15, O0 = z2["O5"], z2["O15"], z2["O0"]
first = np.array([int(c[0])-1 for c in COMBOS])
def mkt(O):
    q = np.where(np.isnan(O)|(O<=0), 0, 1/O); s=q.sum(1, keepdims=True); s[s==0]=np.nan; return q/s
def winp(q):
    return np.stack([np.nansum(q[:, first==l], 1) for l in range(6)], 1)
q60=mkt(O60); m60=winp(q60); m5=winp(mkt(O5)); m15=winp(mkt(O15)); m0=winp(mkt(O0))
P = pd.read_parquet(OUT/"wf_preds.parquet")
Pw = P.pivot(index="race_id", columns="lane", values="p").reindex(rid).to_numpy()
Y = P.pivot(index="race_id", columns="lane", values="is_win").reindex(rid).to_numpy()
be = pd.read_parquet(OUT/"before_entry.parquet")
be["ex_st_val"] = be.ex_st.map(lambda s: parse_st(s)[0]); be["ex_st_f"]=be.ex_st.map(lambda s: parse_st(s)[1])
def piv(col): return be.pivot(index="race_id", columns="lane", values=col).reindex(rid).reindex(columns=range(1,7)).to_numpy().astype(float)
EX=piv("exhibition"); TL=piv("tilt"); EC=piv("ex_course"); ST=piv("ex_st_val"); SF=piv("ex_st_f")
eps=1e-6; L=np.log
rows = {
 "lane": np.tile(np.arange(1,7),(len(rid),1)),
 "lm60": L(m60+eps), "rank60": (-m60).argsort(1).argsort(1),
 "d_0_60": L(m60+eps)-L(m0+eps), "d_5_60": L(m60+eps)-L(m5+eps), "d_15_60": L(m60+eps)-L(m15+eps),
 "lmodel_vs_mkt": L(Pw+eps)-L(m60+eps), "lmodel": L(Pw+eps),
 "ex": EX, "ex_rank": np.argsort(np.argsort(np.nan_to_num(EX, nan=9),1),1), "ex_dbest": EX-np.nanmin(EX,1,keepdims=True), "ex_dmean": EX-np.nanmean(EX,1,keepdims=True),
 "tilt": TL, "excourse_diff": EC-np.arange(1,7), "ex_st": ST, "ex_st_dbest": ST-np.nanmin(ST,1,keepdims=True), "ex_st_f": SF,
}

# --- 舟券太郎由来の特徴量 ---
import sqlite3
EC2=np.where(np.isnan(EC),np.arange(1,7),EC).astype(int)
dup=np.array([len(set(r))<6 for r in EC2]); EC2[dup]=np.arange(1,7)
order=np.argsort(EC2,1); ri=np.arange(len(rid))[:,None]; inv=np.argsort(order,1)
Tc=EX[ri,order]; Sc=ST[ri,order]
padf=lambda M: np.concatenate([np.full((len(rid),1),np.nan),M,np.full((len(rid),1),np.nan)],1)
Tp,Sp=padf(Tc),padf(Sc)
back=lambda M: M[ri,inv]
t_in=back(Tp[:,0:6]-Tc); t_out=back(Tp[:,2:8]-Tc); in_tst=back(Sp[:,0:6])
beat_in=np.zeros_like(Tc); sum_in=np.zeros_like(Tc)
for j in range(6):
    for k in range(j):
        dd=Tc[:,k]-Tc[:,j]; beat_in[:,j]+=(dd>0); sum_in[:,j]+=np.nan_to_num(dd)
beat_in=back(beat_in); sum_in=back(sum_in)
con=sqlite3.connect("file:suimen.db?mode=ro",uri=True)
pe=pd.read_sql("select race_id,lane,reg_no from program_entry",con); rc=pd.read_sql("select reg_no,avg_st from racer",con)
pe=pe.merge(rc,on="reg_no",how="left")
REG=pe.pivot(index="race_id",columns="lane",values="reg_no").reindex(rid).reindex(columns=range(1,7)).to_numpy().astype(float)
AST=pe.pivot(index="race_id",columns="lane",values="avg_st").reindex(rid).reindex(columns=range(1,7)).to_numpy().astype(float)
in_ast=back(padf(AST[ri,order])[:,0:6])
rs=pd.read_csv("analysis/archive/resid_data/racer_stats.csv").set_index("reg"); rcs=pd.read_csv("analysis/archive/resid_data/racer_course_stats.csv")
rcs["k"]=rcs.reg*10+rcs.crs; rcs=rcs.set_index("k")
K=50.0
def rmap(col,ncol):
    r=rs.reindex(REG.reshape(-1)); return (r[col].fillna(0)/(r[ncol].fillna(0)+K)).to_numpy().reshape(-1,6), r[ncol].fillna(0).to_numpy().reshape(-1,6)
r_res,r_n=rmap("res","n"); r_res_tk,_=rmap("res_tk","n_tk"); r_res_al,_=rmap("res_al","n_al")
c=rcs.reindex((REG*10+EC2).reshape(-1)); r_res_cc=(c.res.fillna(0)/(c.n.fillna(0)+K)).to_numpy().reshape(-1,6)
alert_in=(t_in>=0.10).astype(float)
newf={"t_in":t_in,"t_out":t_out,"alert_in":alert_in,"alert_out":(t_out>=0.10).astype(float),"beat_in":beat_in,"sum_in":sum_in,
 "in_tst":in_tst,"in_tst_diff":in_tst-ST,"blocker":((alert_in==1)&((in_ast<=AST-0.02)|(in_tst-ST<=-0.03))).astype(float),
 "r_res":r_res,"r_n":r_n,"r_res_tk":r_res_tk,"r_res_al":r_res_al,"r_res_cc":r_res_cc,"r_react":r_res_tk-r_res}
rows.update(newf)
feats=list(rows)
N=len(rid)
flat = pd.DataFrame({k: v.reshape(-1) for k,v in rows.items()})
flat["race_i"]=np.repeat(np.arange(N),6); flat["y"]=Y.reshape(-1); flat["mon"]=np.repeat(pd.Series(dates).str[:7].to_numpy(),6)
flat["init"]=L(np.clip(m60.reshape(-1),1e-4,1-1e-4)/(1-np.clip(m60.reshape(-1),1e-4,1-1e-4)))
valid = ~np.isnan(m60).any(1) & ~np.isnan(Y).any(1) & (win>=0) & (np.nansum(Y,1)==1)
flat=flat[np.repeat(valid,6)]
params=dict(objective="binary", learning_rate=0.02, num_leaves=15, min_data_in_leaf=400, feature_fraction=0.8,
            bagging_fraction=0.8, bagging_freq=1, lambda_l2=10, verbose=-1)
months=sorted(flat.mon.unique()); A=np.full((N,6),np.nan); report={"feature_sets":{}}
def run(fs, tag):
    A=np.full((N,6),np.nan); imp={}
    for m in months[1:]:
        hist=flat[flat.mon<m]; te=flat[flat.mon==m]
        hm=sorted(hist.mon.unique()); va=hist.mon==hm[-1]
        if len(hm)<2: va = hist.race_i >= hist.race_i.quantile(0.8)
        dtr=lgb.Dataset(hist.loc[~va,fs],hist.loc[~va,"y"],init_score=hist.loc[~va,"init"])
        dva=lgb.Dataset(hist.loc[va,fs],hist.loc[va,"y"],init_score=hist.loc[va,"init"],reference=dtr)
        b=lgb.train(params,dtr,2000,valid_sets=[dva],callbacks=[lgb.early_stopping(100,verbose=False)])
        sc=b.predict(te[fs],raw_score=True,num_iteration=b.best_iteration)+te["init"].to_numpy()
        e=1/(1+np.exp(-sc)); ri=te.race_i.to_numpy(); ln=te.lane.to_numpy()-1
        A[ri,ln]=e
        imp[m]={"iter":b.best_iteration}
    A=A/np.nansum(A,1,keepdims=True)
    return A, imp
def evaluate(A, tag):
    ok=~np.isnan(A).any(1)&valid&(pd.Series(dates).str[:7].to_numpy()>months[0])
    wl=np.nanargmax(np.nan_to_num(Y),1)
    ll_m=-L(m60[ok,wl[ok]]+eps).mean(); ll_a=-L(A[ok,wl[ok]]+eps).mean()
    ratio=A/m60; qa=q60*ratio[:,first]; qa=qa/np.nansum(qa,1,keepdims=True)
    out={"n_races":int(ok.sum()),"win_logloss_market":round(ll_m,4),"win_logloss_adj":round(ll_a,4),"sims":[]}
    hitm=np.zeros_like(O60,bool); hitm[np.arange(N)[win>=0],win[win>=0]]=True
    for cap in [10,20,50]:
        for t in [1.0,1.05,1.1,1.2,1.3]:
            sel=(qa*O60>t)&(O60<cap)&ok[:,None]
            nb=sel.sum(1); m=nb>0
            if m.sum()==0: continue
            S=nb*100.; R=np.where((hitm&sel).any(1),amt,0.)
            od=np.argsort(dates[m],kind="stable"); cum=np.cumsum((R-S)[m][od]); mdd=float((np.maximum.accumulate(np.r_[0,cum])-np.r_[0,cum]).max())
            rng=np.random.default_rng(0); idx=np.where(m)[0]
            bs=[R[j].sum()/S[j].sum() for j in (rng.choice(idx,len(idx)) for _ in range(500))]
            bym=pd.DataFrame({"mon":pd.Series(dates[m]).str[:7],"s":S[m],"r":R[m]}).groupby("mon").sum()
            out["sims"].append({"odds_cap":cap,"ev_t":t,"races":int(m.sum()),"bets":int(nb.sum()),"roi":round(R[m].sum()/S[m].sum(),4),
              "ci95":[round(float(np.percentile(bs,2.5)),3),round(float(np.percentile(bs,97.5)),3)],"hit_rate_race":round(float((hitm&sel).any(1)[m].mean()),4),
              "mdd_yen":int(mdd),"by_month":{k:round(v.r/v.s,3) for k,v in bym.iterrows()}})
    return out
base=[f for f in feats if f not in newf]
sets={"C_+before":base,"D_+funaken":base+list(newf),"E_+funaken_noracer":base+[f for f in newf if not f.startswith("r_")]}
for tag,fs in sets.items():
    A,imp=run(fs,tag); r=evaluate(A,tag); r["iters"]=imp; report["feature_sets"][tag]=r
    np.save(OUT/f"adjF_{tag}.npy",A)
    best=sorted(r["sims"],key=lambda s:-s["roi"])[:3]
    print(tag, r["win_logloss_market"], r["win_logloss_adj"], [(s["odds_cap"],s["ev_t"],s["bets"],s["roi"],s["ci95"]) for s in best], flush=True)
(OUT/"step2_funaken.json").write_text(json.dumps(report,ensure_ascii=False,indent=1),encoding="utf-8"); print("DONE")
