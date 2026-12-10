import sqlite3, time, json, collections, sys
sys.path.insert(0,'.')
from ml import paper_rule as pr
c=sqlite3.connect('file:suimen.db?mode=ro',uri=True)
ids=[r[0] for r in c.execute("select id from race where race_date in ('2026-12-06','2026-12-07','2026-12-08') order by id")]
st=collections.Counter(); nb=0; hits=0; stake=0; ret=0; t=time.time(); ex=None
pay={r[0]:(r[1],r[2]) for r in c.execute("select race_id,combo,amount from payout where bet_type='3t' and race_id in (%s)"%",".join(map(str,ids)))}
for i in ids:
    r=pr.evaluate_race(c,i); st[r['status'] if r['status']!='skip' else r['note']]+=1
    for b in r['bets']:
        nb+=1; stake+=100
        if i in pay and pay[i][0]==b['combo']: hits+=1; ret+=pay[i][1]
    if r['bets'] and ex is None: ex=(i,r)
print("races",len(ids),"sec/race",round((time.time()-t)/len(ids),3)); print(dict(st)); print("bets",nb,"hits",hits,"roi",ret/stake if stake else None)
print(json.dumps(ex,ensure_ascii=False)[:800])
