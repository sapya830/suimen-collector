"""単勝の期待値ルール ウォークフォワード検証（読み取りのみ）。
入力: win_wf_prep.py の base.npz。出力: 引数の出力先に grid.csv / summary.json。
後知恵補正: suimen の3連単（60秒前→確定）で、3連単から逆算した1着確率の動き g=p60/pF を
 枠×勝敗×確率帯ごとに集め、アーカイブの各艇に抽選で当てる。判断時オッズ=確定×g^(-k)、判断時p1=確定p1×g。
 k=1: 単勝も3連単と同じだけ動く / k=1.5, 2: 単勝の方が大きく動く（売上が小さいため）と仮定したストレス。
 払戻は常に確定オッズ（実際の払戻）。"""
import numpy as np, pandas as pd, json, sys, os
IN=sys.argv[1]; OUT=sys.argv[2]; os.makedirs(OUT,exist_ok=True)
ONLY=sys.argv[3] if len(sys.argv)>3 else 'all'  # all / summary / シナリオ名(final,k1.0,k1.5,k2.0)
z=np.load(IN); K=z['K']; OW=z['OW'].astype('float64'); PW=z['PW'].astype('float64'); P1=z['P1'].astype('float64')
o=np.argsort(K,kind='stable'); K,OW,PW,P1=K[o],OW[o],PW[o],P1[o]
Y=(K//10**8).astype(int); N=len(K); WIN=(PW>0)
P1=np.nan_to_num(P1,nan=0.0)
print('races',N,'years',np.unique(Y),flush=True)
# --- drift table ---
p60=z['b_p60'].astype('float64'); pF=z['b_pF'].astype('float64'); wl=z['b_wl']
g=np.where(pF>0,p60/np.maximum(pF,1e-9),1.0); g=np.clip(g,0.2,5)
BINS=[0,.05,.1,.2,.35,.5,1.01]
bwin=np.zeros_like(pF,bool); bwin[np.arange(len(wl)),wl]=True
bb=np.digitize(pF,BINS)-1
drift_stats=[]
pools={}
for l in range(6):
    for w in (0,1):
        allm=(bwin[:,l]==w)
        for j in range(len(BINS)-1):
            m=allm&(bb[:,l]==j); pool=g[m,l]
            if len(pool)<30: pool=g[allm,l]
            pools[(l,w,j)]=pool
        drift_stats.append(dict(lane=l+1,won=w,n=int(allm.sum()),mean_log_g=float(np.log(g[allm,l]).mean()),
            med_g=float(np.median(g[allm,l]))))
ab=np.clip(np.digitize(P1,BINS)-1,0,len(BINS)-2)
def sample_g(seed):
    rng=np.random.default_rng(seed); G=np.ones((N,6))
    for (l,w,j),pool in pools.items():
        m=(WIN[:,l]==w)&(ab[:,l]==j); c=int(m.sum())
        if c: G[m,l]=rng.choice(pool,c)
    return G
# --- rules ---
RULES=[]
for lo in [2,2.5,3,3.5,4,5]:
    for hi in [10,20,1e9]: RULES.append(('L1',dict(lo=lo,hi=hi)))
for th in [1.0,1.05,1.1,1.2,1.3]:
    for mo in [10,20,50]: RULES.append(('XP',dict(th=th,maxo=mo)))
for x in [0.25,0.3,0.35,0.4,0.45]: RULES.append(('R1',dict(x=x)))
for lo in [2.5,3,4]:
    for x in [0.35,0.4,0.45,0.5]: RULES.append(('L1R',dict(lo=lo,x=x)))
def mask(fam,p,D,p1d):
    M=np.zeros((N,6),bool)
    if fam=='L1': M[:,0]=(D[:,0]>=p['lo'])&(D[:,0]<p['hi'])
    elif fam=='XP':
        M=(p1d*D>=p['th'])&(D<p['maxo']); M[:,4:]&=~(D[:,4:]>=10)
    elif fam=='R1': M[:,0]=(p1d[:,0]>0)&(p1d[:,0]<=p['x'])
    elif fam=='L1R': M[:,0]=(D[:,0]>=p['lo'])&(p1d[:,0]>0)&(p1d[:,0]<=p['x'])
    return M
def metrics(M,rows,D,qw):
    Mr=M&rows[:,None]; n=int(Mr.sum())
    if n==0: return dict(n=0)
    ret=PW[Mr]; hits=int((ret>0).sum())
    exp_hits=float(qw[Mr].sum())
    # race-order P&L (row-major = race order, lanes within race)
    prof=(np.where(Mr,PW,0)-100*Mr).sum(1)[rows]; cum=np.cumsum(prof); dd=float((np.maximum.accumulate(np.r_[0,cum])[1:]-cum).max())
    roi=ret.sum()/(100*n); se=ret.std()/100/np.sqrt(n)
    return dict(n=n,hits=hits,hit_rate=hits/n,roi=roi,ci_lo=roi-1.96*se,ci_hi=roi+1.96*se,maxdd_yen=dd,
                ae=hits/exp_hits if exp_hits else None,avg_odds_dec=float(D[Mr].mean()))
SCEN=[('final',None,None)]+[(f'k{k}',k,s) for k in (1.0,1.5,2.0) for s in (11,12,13)]
TR=(Y<=2023); TE=(Y>=2024)
grid=[]
for name,k,seed in SCEN:
    if ONLY in ('summary',) or (ONLY!='all' and ONLY!=name): continue
    if k is None: D=OW; p1d=P1
    else:
        G=sample_g(seed); D=OW*G**(-k); p1d=P1*G
    qw=np.where(np.isfinite(D)&(D>0),1/D,0); qw=qw/np.maximum(qw.sum(1,keepdims=True),1e-9)
    for fam,p in RULES:
        M=mask(fam,p,D,p1d)
        r=dict(scen=name,k=k,seed=seed,fam=fam,params=json.dumps(p))
        for per,rows in (('train',TR),('test',TE)):
            for kk,v in metrics(M,rows,D,qw).items(): r[f'{per}_{kk}']=v
        # yearly test roi
        for yy in range(2017,2026):
            mm=metrics(M,Y==yy,D,qw); r[f'y{yy}']=mm.get('roi'); r[f'n{yy}']=mm.get('n')
        grid.append(r)
    print('done',name,seed,flush=True)
if ONLY!='summary':
    pd.DataFrame(grid).to_csv(f'{OUT}/grid_{ONLY}.csv',index=False)
    if ONLY!='all': print('PART DONE'); sys.exit(0)
import glob
G=pd.concat([pd.read_csv(f) for f in sorted(glob.glob(f'{OUT}/grid_*.csv')) if not f.endswith('grid_all.csv') or ONLY=='all'])
# --- WF selection: choose on train only ---
def pick(df,ncol,rcol,nmin):
    d=df[df[ncol]>=nmin]; return d.loc[d[rcol].idxmax()] if len(d) else None
summ=dict(drift=drift_stats,fixed=[],rolling=[])
G['seed']=G['seed'].fillna(0)
agg=G.groupby(['scen','fam','params']).agg({c:'mean' for c in G.columns if c.startswith(('train_','test_','y','n')) and G[c].dtype!=object}).reset_index()
agg_min=G.groupby(['scen','fam','params'])['test_roi'].min().rename('test_roi_minseed')
agg=agg.join(agg_min,on=['scen','fam','params'])
agg.to_csv(f'{OUT}/grid_seedmean.csv',index=False)
for scen in agg.scen.unique():
    for fam in agg.fam.unique():
        d=agg[(agg.scen==scen)&(agg.fam==fam)]
        b=pick(d,'train_n','train_roi',3000)
        if b is None: continue
        yrs=[b[f'y{yy}'] for yy in range(2017,2026)]
        summ['fixed'].append(dict(scen=scen,fam=fam,params=b.params,train_n=b.train_n,train_roi=b.train_roi,
            test_n=b.test_n,test_roi=b.test_roi,test_roi_minseed=b.test_roi_minseed,test_ci=[b.test_ci_lo,b.test_ci_hi],
            test_hit=b.test_hit_rate,test_maxdd=b.test_maxdd_yen,test_ae=b.test_ae,years_gt1=int(sum(v>1 for v in yrs if v==v))))
    # rolling: test Y in 2020..2025, train 2017..Y-1, pick by summed train roi
    for fam in agg.fam.unique():
        d=agg[(agg.scen==scen)&(agg.fam==fam)].copy(); tot_n=0; tot_ret=0; picks=[]
        for yy in range(2020,2026):
            tr=[x for x in range(2017,yy)]
            n=sum(d[f'n{x}'].fillna(0) for x in tr); ret=sum((d[f'y{x}'].fillna(0)*d[f'n{x}'].fillna(0)) for x in tr)
            d['_n']=n; d['_r']=ret/np.maximum(n,1)
            b=pick(d,'_n','_r',430*len(tr))
            if b is None: continue
            tn=b[f'n{yy}'] or 0; tr_=(b[f'y{yy}'] or 0)*tn; tot_n+=tn; tot_ret+=tr_
            picks.append(dict(year=yy,params=b.params,roi=b[f'y{yy}'],n=tn))
        summ['rolling'].append(dict(scen=scen,fam=fam,test_n=tot_n,test_roi=tot_ret/max(tot_n,1),picks=picks))
json.dump(summ,open(f'{OUT}/summary.json','w'),ensure_ascii=False,indent=1,default=float)
pd.set_option('display.width',250); pd.set_option('display.max_rows',200)
print(pd.DataFrame(summ['drift']).round(3).to_string())
print(pd.DataFrame(summ['fixed']).drop(columns=['test_ci']).round(3).to_string())
print(pd.DataFrame([{k:v for k,v in r.items() if k!='picks'} for r in summ['rolling']]).round(3).to_string())
print('DONE')
