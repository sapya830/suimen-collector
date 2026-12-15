import sqlite3
from datetime import datetime, timedelta, timezone
c=sqlite3.connect("file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro",uri=True,timeout=30)
def ts(s):
    t=datetime.fromisoformat(s); return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
for d in ("2026-12-14",):
  out={s:[0,0,0] for s in (0,15,30)}; N=0; t3s=[]
  for rid,ca in c.execute("select id,close_at from race where race_date=? and close_at is not null",(d,)).fetchall():
    cu=(datetime.strptime(f"{d} {ca}","%Y-%m-%d %H:%M")-timedelta(hours=9)).replace(tzinfo=timezone.utc)
    T={}
    for bt,f in c.execute("select distinct bet_type,fetched_at from odds_ts where race_id=? and bet_type in ('3t','2f')",(rid,)):
        T.setdefault(bt,[]).append((cu-ts(f)).total_seconds())
    N+=1
    t3=[s for s in T.get("3t",[]) if s>=60]; t3v=min(t3) if t3 else None
    pre=[s for s in T.get("2f",[]) if s>0]; end=max(pre) if pre else None
    for sh in out:
        if end is None or t3v is None: continue
        t2=end+sh
        if 150<=t2<=270:
            if abs(t3v-t2)<=150: out[sh][0]+=1
            else: out[sh][1]+=1
        elif t2<150: out[sh][2]+=1
  print(d,N,{f"+{k}s":dict(zip(["ok","差>150","遅すぎ"],v)) for k,v in out.items()})
