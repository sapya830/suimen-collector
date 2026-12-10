import numpy as np,pandas as pd,sqlite3
OD='/mnt/c/Users/saqya/suimen-collector/analysis/archive/resid_data/'
for yy in range(2017,2026):
    z=np.load(OD+f'y{yy}.npz'); ok=z['ok']; OW=z['OW'][ok]; PW=z['PW'][ok]
    out=[]
    for lo,hi in [(3,5),(5,10),(10,1000)]:
        s=(OW[:,0]>=lo)&(OW[:,0]<hi); out.append(f'{lo}-{hi}: n={s.sum()} roi={PW[s,0].sum()/100/max(s.sum(),1):.3f}')
    print(yy,' | '.join(out))
# all races incl returns? check effect of ok filter on archive: use features_base directly
import os
C=sqlite3.connect('file:'+os.path.expanduser('~/fb/features_base.db')+'?mode=ro',uri=True)
rows=C.execute("select o.owin,b.rank,b.status from odds o join boats b on b.race_key=o.race_key and b.lane=1 where o.race_key>=202201010000").fetchall()
ow=np.array([np.frombuffer(r[0],'float32')[0] for r in rows]); rk=np.array([r[1] if r[1] is not None else 0 for r in rows]); st=np.array([r[2] for r in rows])
for lo,hi in [(3,5),(5,10),(10,1000)]:
    s=(ow>=lo)&(ow<hi)&np.isfinite(ow)
    ret=np.where(rk[s]==1,ow[s],0)+np.where(np.isin(st[s],['F','L','K']),1,0)
    print('all races(no filter, refunds=1) 2022-25 lane1',lo,hi,s.sum(),round(ret.mean(),3))
# suimen 2026: last win snapshot
S=sqlite3.connect('file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro',uri=True)
q="""select o.race_id,o.odds,r.rank from odds_ts o join (select race_id,max(fetched_at) mf from odds_ts where bet_type='win' and combo='1' group by race_id) m
 on m.race_id=o.race_id and m.mf=o.fetched_at join result r on r.race_id=o.race_id and r.lane=1 where o.bet_type='win' and o.combo='1'"""
a=pd.read_sql(q,S); a['hit']=a['rank'].astype(str).str.strip().isin(['01','1'])
print('suimen n',len(a))
for lo,hi in [(1,3),(3,5),(5,10),(10,1000)]:
    s=a[(a.odds>=lo)&(a.odds<hi)]; print('suimen lane1 lastsnap',lo,hi,len(s),round((s.odds*s.hit).mean(),3))
