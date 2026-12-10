"""pools_prep の出力から、券種×オッズ帯×EV閾値の回収率を学習(2017-03〜2023)/検証(2024〜2025-11)で集計。
学習期間だけでルールを選び、検証期間の成績・年別・最大DD・確率比較を出す。"""
import sys,numpy as np,pandas as pd,json
D=sys.argv[1]; OUT=sys.argv[2]
POOLS=['win','place','2t','2f','wide','3f','3t']
BANDS=[(1,2),(2,5),(5,10),(10,20),(20,50),(50,100),(100,1e9),(1,1e9),(1,10),(1,30),(10,100)]
THS=[0.8,0.9,1.0,1.05,1.1,1.2,1.3,1.5,1.7,2.0]
def P(*a): print(*a,flush=True)
Z={y:np.load(f'{D}/p{y}.npz') for y in range(2017,2026)}
rows=[]; base=[]
for y,z in Z.items():
    per='train' if y<=2023 else 'valid'
    for p in POOLS:
        o=z[p+'_o']; ev=z[p+'_p']*o; pay=z[p+'_pay']
        for lo,hi in BANDS:
            mb=(o>=lo)&(o<hi)
            for th in THS:
                m=mb&(ev>=th)
                rows.append((per,y,p,f'{lo}-{int(hi) if hi<1e8 else "inf"}',th,int(m.sum()),float(pay[m].sum()/100),int((pay[m]>0).sum()),
                             float((1/o[m]).sum()),float(z[p+'_s'][m].sum()),float(z[p+'_p'][m].sum())))
        for lo in [1,2,5,10,20,50,100]:
            a=z[f'{p}_all_{lo}']; base.append((per,y,p,lo,a[0],a[1]))
T=pd.DataFrame(rows,columns=['period','y','pool','band','th','n','ret','hit','inv','own','p3'])
T.to_csv(f'{OUT}/pools_grid.csv',index=False)
B=pd.DataFrame(base,columns=['period','y','pool','lo','n','ret']).groupby(['pool','lo','period'])[['n','ret']].sum()
B['roi']=B.ret/B.n
P('== 全買い（各券種・オッズ帯の均等買い、券種の控除の確認）'); P(B.roi.unstack('period').round(3).to_string())
G=T.groupby(['pool','band','th','period'])[['n','ret','hit','inv','own','p3']].sum()
G['roi']=G.ret/G.n
W=G.roi.unstack('period'); W['n_tr']=G.n.unstack('period')['train']; W['n_va']=G.n.unstack('period')['valid']
pd.set_option('display.max_rows',2000); pd.set_option('display.width',220)
# 年別の1.0超え年数
Y=T.groupby(['pool','band','th','y'])[['n','ret']].sum(); Y['roi']=Y.ret/Y.n
W['yrs_gt1']=(Y.roi>1.0).groupby(['pool','band','th']).sum(); W['yrs']=Y.roi.groupby(['pool','band','th']).count()
W.round(3).to_csv(f'{OUT}/pools_summary.csv')
P('== EV>=1.0 / 全オッズ帯（1-inf）')
P(W.xs('1-inf',level='band').round(3).to_string())
# 学習で選ぶ：券種ごとに学習件数>=7000（約1000件/年）で学習回収率最大
sel=[]
for p in POOLS:
    w=W.xs(p,level='pool'); w=w[w.n_tr>=7000]
    if len(w)==0: continue
    k=w.train.idxmax(); r=w.loc[k]
    sel.append((p,)+k+(r.n_tr,r.train,r.n_va,r.valid,r.yrs_gt1,r.yrs))
S=pd.DataFrame(sel,columns=['pool','band','th','n_tr','roi_tr','n_va','roi_va','yrs_gt1','yrs'])
P('== 学習期間で選んだルール（券種ごと、学習件数>=7000で学習回収率最大）'); P(S.round(3).to_string())
# 選んだルールの検証期間の詳細（最大DD・的中率・確率比較）、年別
det={}
for _,s in S.iterrows():
    lo,hi=s.band.split('-'); lo=float(lo); hi=1e9 if hi=='inf' else float(hi)
    pnl=[]; yr={}
    for y,z in Z.items():
        o=z[s.pool+'_o']; ev=z[s.pool+'_p']*o; m=(o>=lo)&(o<hi)&(ev>=s.th)
        d=z['d'][z[s.pool+'_r'][m]]; pay=z[s.pool+'_pay'][m]
        yr[y]=(int(m.sum()),float(pay.sum()/100/max(m.sum(),1)))
        if y>=2024: pnl.append(pd.DataFrame({'d':d,'pl':pay-100,'hit':pay>0,'o':o[m],'s':z[s.pool+'_s'][m],'p':z[s.pool+'_p'][m]}))
    v=pd.concat(pnl).sort_values('d'); cum=v.pl.cumsum().values; dd=float((np.maximum.accumulate(np.r_[0,cum])[1:]-cum).max())
    # 連敗
    h=v.hit.values; ls=0; mx=0
    for x in h: ls=0 if x else ls+1; mx=max(mx,ls)
    # ブートストラップ（日単位）
    dd_=v.groupby('d').agg(n=('pl','size'),pl=('pl','sum')); rng=np.random.default_rng(0); bs=[]
    for _ in range(1000):
        ix=rng.integers(0,len(dd_),len(dd_)); bs.append(1+dd_.pl.values[ix].sum()/(100*dd_.n.values[ix].sum()))
    det[f'{s.pool} {s.band} ev>={s.th}']={'valid_n':len(v),'valid_roi':float(1+v.pl.sum()/(100*len(v))),'ci95':[float(np.percentile(bs,2.5)),float(np.percentile(bs,97.5))],
        'hit':float(v.hit.mean()),'inv_odds':float((1/v.o).mean()),'own_pool_prob':float(v.s.mean()),'p_from_3t':float(v.p.mean()),'maxDD_yen':dd,'max_losing_streak':mx,'by_year':yr}
    P(s.pool,s.band,s.th,json.dumps(det[f'{s.pool} {s.band} ev>={s.th}'],ensure_ascii=False))
json.dump(det,open(f'{OUT}/pools_selected.json','w'),ensure_ascii=False,indent=1)
P('DONE')
