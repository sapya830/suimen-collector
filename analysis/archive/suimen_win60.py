"""単勝・複勝の締切前オッズ（12/9〜取得）を使い、3連単60秒前逆算確率×単勝60秒前オッズ で選んだ場合の実際の回収率を確かめる。読み取り専用。
使い方: python3 -u suimen_win60.py <suimen.db> <from_date> <out.json>"""
import sqlite3,sys,json,numpy as np,pandas as pd
from datetime import datetime,timedelta
DB,FROM,OUT=sys.argv[1:4]
C=sqlite3.connect(f'file:{DB}?mode=ro',uri=True,timeout=60); C.execute('pragma busy_timeout=60000')
C3T=[(a,b,c) for a in range(6) for b in range(6) for c in range(6) if len({a,b,c})==3]
k3={'-'.join(str(x+1) for x in t):j for j,t in enumerate(C3T)}
M1=np.zeros((120,6)); MP=np.zeros((120,6))
for j,(a,b,c) in enumerate(C3T): M1[j,a]=1; MP[j,a]=1; MP[j,b]=1
R=pd.read_sql(f"select id,race_date,close_at from race where race_date>='{FROM}' and close_at is not null",C)
rows=[]
for r in R.itertuples():
    cu=datetime.strptime(f'{r.race_date} {r.close_at}','%Y-%m-%d %H:%M')-timedelta(hours=9)
    lim60=(cu-timedelta(seconds=60)).strftime('%Y-%m-%dT%H:%M:%S'); limc=cu.strftime('%Y-%m-%dT%H:%M:%S')
    snaps={}
    for b,c,o,t in C.execute("select bet_type,combo,odds,fetched_at from odds_ts where race_id=? and bet_type in ('3t','win','place')",(r.id,)):
        snaps.setdefault((b,t),{})[c]=o
    def board(b,lim):
        ts=sorted(t for (bb,t) in snaps if bb==b and (lim is None or t<=lim))
        return (snaps[(b,ts[-1])],ts[-1]) if ts else (None,None)
    b3,t3=board('3t',lim60); bw,tw=board('win',lim60); bwf,_=board('win',None); bpf,_=board('place',None); bp,_=board('place',lim60)
    res=dict(C.execute("select lane,rank from result where race_id=?",(r.id,)).fetchall())
    if not b3 or not bw or not bwf or not res: continue
    if any(v not in ('01','02','03','04','05','06') for v in res.values()): continue   # 返還等
    O3=np.full(120,np.nan)
    for c,o in b3.items():
        if c in k3 and o: O3[k3[c]]=o
    if np.isfinite(O3).sum()<100: continue
    ow=np.array([bw.get(str(l+1)) or np.nan for l in range(6)],float); owf=np.array([bwf.get(str(l+1)) or np.nan for l in range(6)],float)
    opf=np.array([bpf.get(str(l+1)) or np.nan for l in range(6)],float) if bpf else np.full(6,np.nan)
    op=np.array([bp.get(str(l+1)) or np.nan for l in range(6)],float) if bp else np.full(6,np.nan)
    rk={int(l):int(v) for l,v in res.items()}
    rows.append((r.id,r.race_date,O3,ow,owf,op,opf,rk,(cu-datetime.fromisoformat(tw[:19])).total_seconds()))
print('races',len(rows),flush=True)
O3=np.stack([x[2] for x in rows]); OW=np.stack([x[3] for x in rows]); OWF=np.stack([x[4] for x in rows]); OP=np.stack([x[5] for x in rows]); OPF=np.stack([x[6] for x in rows])
first=np.array([[l for l,v in x[7].items() if v==1][0]-1 for x in rows]); second=np.array([[l for l,v in x[7].items() if v==2][0]-1 for x in rows])
lag=np.array([x[8] for x in rows])
q=np.where(np.isfinite(O3),1/O3,0); q/=q.sum(1,keepdims=True); p1=q@M1; pp=q@MP
N=len(rows); WIN=np.zeros((N,6),bool); WIN[np.arange(N),first]=True
PAYW=np.where(WIN,OWF*100,0)   # 単勝払戻＝確定単勝オッズ×100（suimen payoutに単勝が無いため）
out={'races':N,'dates':[rows[0][1],rows[-1][1]],'win_snapshot_sec_before_close_median':float(np.median(lag))}
# 判断時→確定の単勝オッズの動き（勝った艇／負けた艇）
lr=np.log(OWF/OW); m=np.isfinite(lr)
out['win_logratio_final_over_60s']={'winners_mean':float(lr[m&WIN].mean()),'losers_mean':float(lr[m&~WIN].mean()),'sd':float(lr[m].std()),'n_winners':int((m&WIN).sum())}
res={}
for name,O_sel in [('select_by_60s_win_odds',OW),('select_by_final_win_odds(後知恵)',OWF)]:
    ev=p1*O_sel
    for lo,hi in [(1,10),(1,30),(10,20),(1,1e9)]:
        for th in [1.0,1.1,1.2,1.3,1.5,1.7]:
            s=np.isfinite(ev)&(ev>=th)&(O_sel>=lo)&(O_sel<hi)
            n=int(s.sum())
            if n==0: continue
            res[f'{name} {lo}-{hi if hi<1e8 else "inf"} ev>={th}']={'n':n,'roi':round(float(PAYW[s].sum()/100/n),3),'hit':round(float(WIN[s].mean()),3),'p1':round(float(p1[s].mean()),3),'inv_odds_60s':round(float((1/OW[s]).mean()),3)}
out['rules']=res
# 参考: 単勝全買い
okw=np.isfinite(OWF); out['win_all_bets_roi']=float(PAYW[okw].sum()/100/okw.sum())
json.dump(out,open(OUT,'w'),ensure_ascii=False,indent=1)
for k,v in out.items():
    if k!='rules': print(k,v)
for k,v in res.items(): print(k,v)
print('DONE')
