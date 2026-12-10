"""suimen_pools.py の出力で、券種間の歪みルールを 3連単確定オッズ版 / 60秒前オッズ版 の確率で評価する。"""
import sys,json,numpy as np
z=np.load(sys.argv[1],allow_pickle=True); OUT=sys.argv[2]
C3T=[(a,b,c) for a in range(6) for b in range(6) for c in range(6) if len({a,b,c})==3]
C2T=[(a,b) for a in range(6) for b in range(6) if a!=b]
C2F=[(a,b) for a in range(6) for b in range(a+1,6)]
C3F=[(a,b,c) for a in range(6) for b in range(a+1,6) for c in range(b+1,6)]
i2t={t:j for j,t in enumerate(C2T)}; i2f={t:j for j,t in enumerate(C2F)}; i3f={t:j for j,t in enumerate(C3F)}
M={'win':np.zeros((120,6)),'2t':np.zeros((120,30)),'2f':np.zeros((120,15)),'3f':np.zeros((120,20))}
for j,(a,b,c) in enumerate(C3T):
    M['win'][j,a]=1; M['2t'][j,i2t[(a,b)]]=1; M['2f'][j,i2f[tuple(sorted((a,b)))]]=1; M['3f'][j,i3f[tuple(sorted((a,b,c)))]]=1
win3=z['win3'].astype(int); dates=z['dates'].astype(str); N=len(win3)
first=np.array([C3T[w][0] if w>=0 else -1 for w in win3])
PAY={b:z[f'P_{b}'].copy() for b in ('2t','2f','3f')}
OW=z['O_win']; PAY['win']=np.zeros((N,6)); okw=first>=0; PAY['win'][np.where(okw)[0],first[okw]]=OW[np.where(okw)[0],first[okw]]*100
OD={'win':OW,'2t':z['O_2t'],'2f':z['O_2f'],'3f':z['O_3f']}
def mkt(O):
    q=np.where(np.isfinite(O)&(O>0),1/np.where(np.isfinite(O)&(O>0),O,1),0); s=q.sum(1,keepdims=True); s[s==0]=np.nan; return q/s
Q={'final3t':mkt(z['OF']),'60s3t':mkt(z['O60'])}
valid=(win3>=0)&np.isfinite(z['O60']).any(1)
RULES=[('win',10,20,1.7),('2t',1,30,1.2),('2f',10,20,1.3),('3f',1,30,1.2)]
for b in ['win','2t','2f','3f']:
    for lo,hi in [(1,10),(1,30),(10,20),(1,1e9)]:
        for th in [1.0,1.1,1.2,1.3,1.5,1.7]:
            if (b,lo,hi,th) not in RULES: RULES.append((b,lo,hi,th))
res={}
def stats(m,o,pay,p,own):
    n=int(m.sum())
    if n==0: return {'n':0}
    d=dates[np.nonzero(m)[0]]; pl=(pay[m]-100); order=np.argsort(d,kind='stable'); cum=np.cumsum(pl[order]); dd=float((np.maximum.accumulate(np.r_[0,cum])[1:]-cum).max())
    rng=np.random.default_rng(0); ud,inv=np.unique(d,return_inverse=True); dn=np.bincount(inv); dp=np.bincount(inv,weights=pl)
    bs=[1+dp[ix].sum()/(100*dn[ix].sum()) for ix in (rng.integers(0,len(ud),len(ud)) for _ in range(1000))]
    late=d>='2026-10-01'
    return {'n':n,'roi':round(float(pay[m].mean()/100),3),'ci95':[round(float(np.percentile(bs,2.5)),3),round(float(np.percentile(bs,97.5)),3)],
            'hit':round(float((pay[m]>0).mean()),4),'inv_odds':round(float((1/o[m]).mean()),4),'own_pool_prob':round(float(own[m].mean()),4),'p_from_3t':round(float(p[m].mean()),4),
            'maxDD_yen':dd,'roi_7_9':round(float(pay[m][~late].mean()/100),3) if (~late).any() else None,'n_7_9':int((~late).sum()),
            'roi_10_12':round(float(pay[m][late].mean()/100),3) if late.any() else None,'n_10_12':int(late.sum())}
base={}
for b in ['win','2t','2f','3f']:
    o=OD[b]; okb=valid&(PAY[b].sum(1)>0)&np.isfinite(o).any(1); m=okb[:,None]&np.isfinite(o)
    base[b]={'races':int(okb.sum()),'all_bets_roi':round(float(PAY[b][m].sum()/100/m.sum()),3)}
print('base',base,flush=True)
for src,q in Q.items():
    for b,lo,hi,th in RULES:
        o=OD[b]; p=q@M[b]; own=mkt(o); okb=valid&(PAY[b].sum(1)>0)&np.isfinite(o).any(1)
        m=okb[:,None]&np.isfinite(o)&(o>=lo)&(o<hi)&(p*o>=th)
        r=stats(m,o,PAY[b],p,own); res[f'{src} {b} {lo}-{hi if hi<1e8 else "inf"} ev>={th}']=r
for k,v in res.items():
    if v['n']>0: print(k,v['n'],v['roi'],v['ci95'],'7-9:',v['roi_7_9'],'10-12:',v['roi_10_12'],'hit',v['hit'],'p3t',v['p_from_3t'],'1/o',v['inv_odds'],flush=True)
json.dump({'base':base,'rules':res},open(OUT,'w'),ensure_ascii=False,indent=1)
print('DONE')
