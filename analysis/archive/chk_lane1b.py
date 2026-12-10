import numpy as np,pandas as pd,sqlite3,datetime as dt
def P(*a): print(*a,flush=True)
OD='/mnt/c/Users/saqya/suimen-collector/analysis/archive/resid_data/'
COMBO3=[(a,b,c) for a in range(6) for b in range(6) for c in range(6) if len({a,b,c})==3]
first1=np.array([a==0 for a,b,c in COMBO3])
for per,yrs in [('train2017-23',range(2017,2024)),('valid2024-25',range(2024,2026))]:
    W=[];T=[]
    for yy in yrs:
        z=np.load(OD+f'y{yy}.npz'); ok=z['ok']; OW=z['OW'][ok]; PW=z['PW'][ok]; O3=z['O3'][ok]; P3=z['P3'][ok]
        W.append((OW[:,0],PW[:,0])); T.append((OW[:,0],O3[:,first1],P3[:,first1]))
    ow=np.concatenate([a for a,b in W]); pw=np.concatenate([b for a,b in W])
    o1=np.concatenate([a for a,b,c in T]); o3=np.concatenate([b for a,b,c in T]); p3=np.concatenate([c for a,b,c in T])
    for lo,hi in [(1,2),(2,3),(3,4),(4,5),(5,7),(7,10),(10,20),(20,1000),(3,1000)]:
        s=(ow>=lo)&(ow<hi); r=pw[s]/100
        s3=(o1>=lo)&(o1<hi); x=p3[s3]/100
        P(per,f'lane1 win {lo}-{hi}: n={s.sum()} roi={r.mean():.3f} se={r.std()/np.sqrt(max(s.sum(),1)):.3f} | 3t 1-x-x all20: bets={x.size} roi={x.mean():.3f}')
# suimen 2026: snapshot nearest before close-60s
S=sqlite3.connect('file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro',uri=True)
R=pd.read_sql("select id race_id,race_date,close_at from race where race_date>='2026-07-12'",S)
res=pd.read_sql("select race_id,lane,rank from result r where race_id in (select id from race where race_date>='2026-07-12')",S)
o=pd.read_sql("select race_id,combo,odds,fetched_at from odds_ts where bet_type='win'",S)
P('odds rows',len(o))
R['close']=pd.to_datetime(R.race_date+' '+R.close_at).dt.tz_localize('Asia/Tokyo').dt.tz_convert('UTC')
o['t']=pd.to_datetime(o.fetched_at,utc=True,format='ISO8601')
o=o.merge(R[['race_id','close']],on='race_id'); o['dt']=(o.close-o.t).dt.total_seconds()
for lab,lo,hi in [('60-180s前',60,180),('10-60s前',10,60),('最終(締切後含む)',-1e9,1e9)]:
    x=o[(o.dt>=lo)&(o.dt<hi)].sort_values('t').groupby(['race_id','combo']).tail(1)
    x=x.pivot_table(index='race_id',columns='combo',values='odds')
    if '1' not in x.columns: continue
    rr=res[res.lane==1].set_index('race_id')['rank'].astype(str).str.strip()
    w=x[['1']].join(rr,how='inner'); w['hit']=w['rank'].isin(['01','1']); w['ret']=w['1']*w.hit
    for a,b in [(1,3),(3,5),(5,10),(10,1000),(3,1000)]:
        s=w[(w['1']>=a)&(w['1']<b)]; P('suimen',lab,f'{a}-{b}',len(s),round(s.ret.mean(),3))
P('DONE')
