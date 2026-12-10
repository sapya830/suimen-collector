import sqlite3, numpy as np, json
from datetime import datetime, timedelta
c=sqlite3.connect('file:suimen.db?mode=ro',uri=True,timeout=20)
races=c.execute("select id,race_date,close_at from race where race_date>='2026-12-09' and close_at is not null").fetchall()
res={l:[] for l in range(1,7)}; rows=[]
for rid,d,ca in races:
    ts=[r[0] for r in c.execute("select distinct fetched_at from odds_ts where race_id=? and bet_type='win' order by fetched_at",(rid,))]
    if len(ts)<2: continue
    close=datetime.strptime(f"{d} {ca}","%Y-%m-%d %H:%M")-timedelta(hours=9)
    pre=[t for t in ts if t[:19]<=close.strftime("%Y-%m-%dT%H:%M:%S")]
    post=[t for t in ts if t[:19]>(close+timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%S")]
    if not pre or not post: continue
    def b(t): return {int(k[0]):v for k,v in c.execute("select combo,odds from odds_ts where race_id=? and bet_type='win' and fetched_at=?",(rid,t)) if v}
    P=b(pre[-1]); F=b(post[-1])
    secs=(close-datetime.strptime(pre[-1][:19],"%Y-%m-%dT%H:%M:%S")).total_seconds()
    win=c.execute("select lane from result where race_id=? and trim(rank)='1'",(rid,)).fetchone()
    rows.append(dict(rid=rid,secs=secs,pre=P,fin=F,win=win[0] if win else None))
json.dump(rows,open('/sessions/'+__import__('os').environ['HOME'].split('/')[-1]+'/winwf/windrift.json','w') if False else open(__import__('os').path.expanduser('~/winwf/windrift.json'),'w'))
print(len(races),len(rows))
