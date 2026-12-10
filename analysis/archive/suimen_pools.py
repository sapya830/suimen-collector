"""券種間の歪みの確認（suimen.db 2026-07-13〜12-08）。読み取り専用。
3連単の 60秒前オッズ／確定オッズ から逆算した確率 × 他券種（2連単・2連複・3連複・単勝・拡連複・複勝）の確定オッズ。
払戻は suimen の payout（2t/2f/3f）、単勝は1着艇の確定単勝オッズ×100で近似。拡連複・複勝は払戻が無いので下限オッズでの参考集計のみ。
使い方: python3 -u suimen_pools.py <suimen.db> <boards.npz> <out.npz>"""
import sqlite3,sys,numpy as np
DB,BOARDS,OUT=sys.argv[1:4]
C=sqlite3.connect(f'file:{DB}?mode=ro',uri=True,timeout=60); C.execute('pragma busy_timeout=60000')
z=np.load(BOARDS,allow_pickle=True); rid=z['rid'].astype(int); N=len(rid); pos={r:i for i,r in enumerate(rid)}
C3T=[(a,b,c) for a in range(6) for b in range(6) for c in range(6) if len({a,b,c})==3]
C2T=[(a,b) for a in range(6) for b in range(6) if a!=b]
C2F=[(a,b) for a in range(6) for b in range(a+1,6)]
C3F=[(a,b,c) for a in range(6) for b in range(a+1,6) for c in range(b+1,6)]
key=lambda t:'-'.join(str(x+1) for x in t)
IDX={'2t':{key(t):j for j,t in enumerate(C2T)},'2f':{key(t):j for j,t in enumerate(C2F)},'k':{key(t):j for j,t in enumerate(C2F)},
     '3f':{key(t):j for j,t in enumerate(C3F)},'win':{str(l+1):l for l in range(6)},'place':{str(l+1):l for l in range(6)}}
SZ={'2t':30,'2f':15,'k':15,'3f':20,'win':6,'place':6}
O={b:np.full((N,SZ[b]),np.nan) for b in SZ}; PAY={b:np.zeros((N,SZ[b])) for b in ('2t','2f','3f','win')}
first=np.full(N,-1)
for s in range(0,N,400):
    ch=[int(x) for x in rid[s:s+400]]; q=','.join(map(str,ch))
    last={(r,b):t for r,b,t in C.execute(f"select race_id,bet_type,max(fetched_at) from odds_ts where race_id in ({q}) and bet_type in ('2t','2f','3f','k','win','place') group by race_id,bet_type")}
    for r,b,c,o,t in C.execute(f"select race_id,bet_type,combo,odds,fetched_at from odds_ts where race_id in ({q}) and bet_type in ('2t','2f','3f','k','win','place')"):
        if last.get((r,b))!=t or o is None: continue
        j=IDX[b].get(c)
        if j is not None: O[b][pos[r],j]=o
    for r,b,c,a in C.execute(f"select race_id,bet_type,combo,amount from payout where race_id in ({q}) and bet_type in ('2t','2f','3f')"):
        j=IDX[b].get(c) if c else None
        if j is not None and a: PAY[b][pos[r],j]=a
    for r,l in C.execute(f"select race_id,lane from result where race_id in ({q}) and rank=1"):
        first[pos[r]]=l-1
    if s%4000==0: print(s,flush=True)
ok=first>=0
PAY['win'][np.where(ok)[0],first[ok]]=O['win'][np.where(ok)[0],first[ok]]*100
np.savez_compressed(OUT,rid=rid,dates=z['dates'],O60=z['O60'],OF=z['OF'],win3=z['win'],amt3=z['amt'],first=first,
    **{f'O_{b}':O[b] for b in O},**{f'P_{b}':PAY[b] for b in PAY})
print('races',N,'with 2t final',int(np.isfinite(O['2t']).any(1).sum()),'2t payout',int((PAY['2t'].sum(1)>0).sum()),'win',int(ok.sum()),flush=True)
print('DONE',flush=True)
