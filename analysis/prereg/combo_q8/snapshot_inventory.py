import sqlite3, sys, json
from datetime import datetime, timedelta, timezone
from collections import defaultdict
c=sqlite3.connect("file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro",uri=True,timeout=30)
c.execute("PRAGMA busy_timeout=10000")
print(c.execute("select sql from sqlite_master where name='odds_ts'").fetchone()[0],flush=True)
print([r for r in c.execute("select name,sql from sqlite_master where type='index' and tbl_name='odds_ts'")],flush=True)
mx=c.execute("select max(id) from odds_ts").fetchone()[0]
print("bet_types recent",c.execute("select bet_type,count(*) from odds_ts where id>? group by 1",(mx-300000,)).fetchall(),flush=True)
dates=[r[0] for r in c.execute("select distinct race_date from race order by 1")]
print("race dates",dates[0],dates[-1],len(dates),flush=True)
def ts(s):
    t=datetime.fromisoformat(s); return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
agg=defaultdict(lambda: defaultdict(int))
for d in dates:
    if d>"2026-12-13": continue
    for rid,ca in c.execute("select id,close_at from race where race_date=?",(d,)).fetchall():
        if not ca: continue
        cu=(datetime.strptime(f"{d} {ca}","%Y-%m-%d %H:%M")-timedelta(hours=9)).replace(tzinfo=timezone.utc)
        a=agg[d]; a["races"]+=1
        if c.execute("select 1 from payout where race_id=? and bet_type='2f' limit 1",(rid,)).fetchone(): a["res2f"]+=1
        T=defaultdict(list)
        for bt,f in c.execute("select distinct bet_type,fetched_at from odds_ts where race_id=?",(rid,)):
            T[bt].append((cu-ts(f)).total_seconds())
        for bt,v in T.items():
            a["any_"+bt]+=1
            if any(-1e9<s for s in v) and any(s<=0 for s in v): pass
        s3=[s for s in T.get("3t",[]) if s>=60]
        t3=min(s3) if s3 else None
        if t3 is not None and t3<=180: a["3t60"]+=1
        if any(240<=s<=420 for s in T.get("3t",[])): a["3t300"]+=1
        q=[s for s in T.get("2f",[]) if 150<=s<=270]
        if q: a["2f_w"]+=1
        q3=[s for s in T.get("2f",[]) if 120<=s<=240]
        if q3: a["2f_3min"]+=1
        if t3 is not None and t3<=180 and q and abs(t3-min(q))<=150: a["pair150"]+=1
        if t3 is not None and t3<=180 and q and abs(t3-min(q))<=150 and any(240<=s<=420 for s in T.get("3t",[])): a["pair150_b"]+=1
        w=[s for s in T.get("1t",[])+T.get("win",[]) if s>=60]
        if w and min(w)<=180: a["win60"]+=1
    print(d,json.dumps(agg[d]),flush=True)
