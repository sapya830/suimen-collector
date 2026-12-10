"""券種間の歪み：3連単確定オッズから逆算した確率で、他券種（単勝・複勝・2連単・2連複・拡連複・3連複）を評価する。
年ごとに候補（EV>=0.8）の買い目を npz に出す。返還(F/L/欠)のあったレースは除外。
使い方: python3 -u pools_prep.py <features_base.db> <features_pools.db> <outdir>"""
import sqlite3,sys,os,numpy as np,pandas as pd
FB,FP,OUT=sys.argv[1:4]; os.makedirs(OUT,exist_ok=True)
CB=sqlite3.connect(FB); CP=sqlite3.connect(FP)
C3T=[(a,b,c) for a in range(6) for b in range(6) for c in range(6) if len({a,b,c})==3]
C2T=[(a,b) for a in range(6) for b in range(6) if a!=b]
C2F=[(a,b) for a in range(6) for b in range(a+1,6)]
C3F=[(a,b,c) for a in range(6) for b in range(a+1,6) for c in range(b+1,6)]
code=lambda t:int(''.join(str(x+1) for x in t))
# 変換行列（q3[120] -> 各券種の確率）
M2T=np.zeros((120,30)); M2F=np.zeros((120,15)); M3F=np.zeros((120,20)); MW=np.zeros((120,15)); M1=np.zeros((120,6)); MPL=np.zeros((120,6))
i2t={t:j for j,t in enumerate(C2T)}; i2f={t:j for j,t in enumerate(C2F)}; i3f={t:j for j,t in enumerate(C3F)}
for j,(a,b,c) in enumerate(C3T):
    M1[j,a]=1; MPL[j,a]=1; MPL[j,b]=1
    M2T[j,i2t[(a,b)]]=1; M2F[j,i2f[tuple(sorted((a,b)))]]=1; M3F[j,i3f[tuple(sorted((a,b,c)))]]=1
    for p in [(a,b),(a,c),(b,c)]: MW[j,i2f[tuple(sorted(p))]]=1
POOLS={'win':(M1,[x+1 for x in range(6)]),'place':(MPL,[x+1 for x in range(6)]),'2t':(M2T,[code(t) for t in C2T]),
       '2f':(M2F,[code(t) for t in C2F]),'wide':(MW,[code(t) for t in C2F]),'3f':(M3F,[code(t) for t in C3F]),'3t':(np.eye(120),[code(t) for t in C3T])}
bad=set(pd.read_sql("select distinct race_key from boats where status in ('F','L','K','X','N')",CB).race_key)
for y in range(2017,2026):
    R=pd.read_sql(f"select race_key,d,jcd,race_no from races where valid=1 and d between {y}0101 and {y}1231 and d<20251201",CB)
    R=R[~R.race_key.isin(bad)].reset_index(drop=True); pos={k:i for i,k in enumerate(R.race_key)}; n=len(R)
    O={p:np.full((n,len(POOLS[p][1])),np.nan,'float32') for p in POOLS}; PAY={p:np.zeros((n,len(POOLS[p][1])),'float32') for p in POOLS}
    for k,a,b,w in CB.execute(f"select race_key,o3t,o2t,owin from odds where race_key between {y}00000000 and {y}99999999"):
        i=pos.get(k)
        if i is None: continue
        O['3t'][i]=np.frombuffer(a,'float32'); O['2t'][i]=np.frombuffer(b,'float32'); O['win'][i]=np.frombuffer(w,'float32')
    for k,a,b,c,e in CP.execute(f"select race_key,o2f,owide,o3f,oplace from odds where race_key between {y}00000000 and {y}99999999"):
        i=pos.get(k)
        if i is None: continue
        O['2f'][i]=np.frombuffer(a,'float32'); O['wide'][i]=np.frombuffer(b,'float32')[:15]; O['3f'][i]=np.frombuffer(c,'float32'); O['place'][i]=np.frombuffer(e,'float32')[:6]
    cidx={p:{c:j for j,c in enumerate(POOLS[p][1])} for p in POOLS}
    for con in (CB,CP):
        for k,bt,c,a in con.execute(f"select race_key,bet_type,combo,amount from payout where race_key between {y}00000000 and {y}99999999"):
            i=pos.get(k)
            if i is None or bt not in PAY: continue
            j=cidx[bt].get(c)
            if j is not None: PAY[bt][i,j]=a
    ok=(np.isfinite(O['3t']).sum(1)>=100)&(PAY['3t'].sum(1)>0)
    q3=np.where(np.isfinite(O['3t']),1/O['3t'],0); q3=q3/np.maximum(q3.sum(1,keepdims=True),1e-9)
    out={'d':R.d.values.astype('int32'),'jcd':R.jcd.values.astype('int8'),'rno':R.race_no.values.astype('int8')}
    for p,(M,combos) in POOLS.items():
        pr=(q3@M).astype('float32'); o=O[p]
        okp=ok&(PAY[p].sum(1)>0)&np.isfinite(o).any(1)
        own=np.where(np.isfinite(o),1/o,0); share=own/np.maximum(own.sum(1,keepdims=True),1e-9)   # 自券種のオッズ逆算確率（控除除去、複勝・ワイドは下限オッズで近似）
        ev=pr*o
        sel=okp[:,None]&np.isfinite(ev)&(ev>=0.8)
        ri,cj=np.nonzero(sel)
        out[p+'_r']=ri.astype('int32'); out[p+'_c']=cj.astype('int8'); out[p+'_o']=o[ri,cj]; out[p+'_p']=pr[ri,cj]
        out[p+'_s']=share[ri,cj].astype('float32'); out[p+'_pay']=PAY[p][ri,cj]
        out[p+'_nr']=np.array([okp.sum()])
        # 全買い目の基準（帯別の均等買い用に、券種の全組の払戻合計・件数を帯別に）
        oo=np.where(okp[:,None],o,np.nan)
        for lo,hi in [(1,2),(2,5),(5,10),(10,20),(20,50),(50,100),(100,1e9)]:
            m=np.isfinite(oo)&(oo>=lo)&(oo<hi)
            out[f'{p}_all_{lo}']=np.array([m.sum(),PAY[p][m].sum()/100],'float64')
    np.savez_compressed(f'{OUT}/p{y}.npz',**out)
    print(y,'races',n,'ok',int(ok.sum()),{p:int(out[p+'_nr'][0]) for p in POOLS},flush=True)
print('DONE',flush=True)
