import sqlite3
from datetime import datetime, timedelta, timezone
from collections import Counter
c=sqlite3.connect("file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro",uri=True,timeout=60); c.execute("PRAGMA busy_timeout=10000")
def ts(s):
    t=datetime.fromisoformat(s); return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
now=datetime.now(timezone.utc)
for d in ["2026-12-14","2026-12-15"]:
  for sh in (0,30):
    N=0; cnt=Counter(); pools=[]
    for rid,ca in c.execute("select id,close_at from race where race_date=? and close_at is not null",(d,)).fetchall():
        cu=(datetime.strptime(f"{d} {ca}","%Y-%m-%d %H:%M")-timedelta(hours=9)).replace(tzinfo=timezone.utc)
        if cu>now-timedelta(minutes=5): continue
        N+=1
        B={}
        for bt,f in c.execute("select distinct bet_type,fetched_at from odds_ts where race_id=? and bet_type in ('3t','2f')",(rid,)):
            B.setdefault(bt,[]).append(((cu-ts(f)).total_seconds(),f))
        t3=[x for x in B.get("3t",[]) if 60<=x[0]<=180]; t3=min(t3) if t3 else None
        t3b=[x for x in B.get("3t",[]) if 240<=x[0]<=420]
        pre=[x for x in B.get("2f",[]) if x[0]>0]
        t2=None
        if pre:
            s,f=max(pre,key=lambda x:-x[0])  # latest pre-close
            s2=s+sh
            if 150<=s2<=270: t2=(s2,f)
        n6=c.execute("select count(*) from program_entry where race_id=?",(rid,)).fetchone()[0]
        timing = (t2 is None) or (t3 is not None and abs(t3[0]-t2[0])>150)
        zero=False
        if t2:
            z=c.execute("select count(*) from odds_ts where race_id=? and bet_type='2f' and fetched_at=? and not odds>0",(rid,t2[1])).fetchone()[0]
            zero=z>0
        tri = t3 is None or not t3b or n6!=6
        if not(timing or zero or tri): cnt["ok"]+=1
        elif timing: cnt["2f時刻(板なし/窓外/差>150)"]+=1
        elif zero: cnt["0.0倍のみ"]+=1
        else: cnt["3連単の窓・出走数"]+=1
        if zero and not timing and not tri: cnt["_0.0が唯一の理由"]+=1
    print(d,f"shift+{sh}",N,{k:(v,round(v/N,3)) for k,v in sorted(cnt.items())},flush=True)
