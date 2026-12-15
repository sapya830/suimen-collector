import sqlite3, math, statistics as st
from datetime import datetime, timedelta, timezone
from collections import Counter
c=sqlite3.connect("file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro",uri=True,timeout=60); c.execute("PRAGMA busy_timeout=10000")
def ts(s):
    t=datetime.fromisoformat(s); return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
now=datetime.now(timezone.utc)
boards=[]
for d in ["2026-12-12","2026-12-13","2026-12-14","2026-12-15"]:
  for rid,ca in c.execute("select id,close_at from race where race_date=? and close_at is not null",(d,)).fetchall():
    cu=(datetime.strptime(f"{d} {ca}","%Y-%m-%d %H:%M")-timedelta(hours=9)).replace(tzinfo=timezone.utc)
    if cu>now-timedelta(minutes=5): continue
    for (f,) in c.execute("select distinct fetched_at from odds_ts where race_id=? and bet_type='2f'",(rid,)).fetchall():
        s=(cu-ts(f)).total_seconds()
        if not 0<s<=400: continue
        od={cb:o for cb,o in c.execute("select combo,odds from odds_ts where race_id=? and bet_type='2f' and fetched_at=?",(rid,f))}
        z=[k for k,o in od.items() if o==0]
        if z and len(z)<5 and all(o is not None for o in od.values()) and len(od)==15: boards.append(od)
print("boards with 1-4 zeros",len(boards))
# is max odds a 1-vote level?
rep=0; ratio=[]
for od in boards:
    nz=sorted([o for o in od.values() if o>0],reverse=True)
    if nz.count(nz[0])>=2: rep+=1
    lv=sorted(set(nz),reverse=True)
    if len(lv)>=2: ratio.append(lv[0]/lv[1])
print("max odds repeated (>=2 combos same max)",rep, "ratio max/second level median",round(st.median(ratio),2), "share ratio in 1.9-2.1",round(sum(1.9<=r<=2.1 for r in ratio)/len(ratio),2))
def q2(od,mode,k=2):
    mx=max(o for o in od.values() if o>0)
    w={}
    for cb,o in od.items():
        if o>0: w[cb]=1/(o+0.05)
        else: w[cb]=1/(k*mx+0.05)
    if mode=="jeffreys":   # votes v ∝ 1/O scaled so max-odds combo = 1 vote; add 0.5 vote to every combo
        v={cb:(mx/o if o>0 else 0.0) for cb,o in od.items()}
        w={cb:vv+0.5 for cb,vv in v.items()}
    s=sum(w.values()); return {cb:x/s for cb,x in w.items()}
base=[q2(od,"k",2) for od in boards]
print("variant | zero-combo q2 mass median/max | max |log change| of nonzero combos vs k=2 (median over boards / max) | candidate(2-50x) q2 max rel change")
for name,mode,k in [("k=1","k",1),("k=1.5","k",1.5),("k=2(草案)","k",2),("k=3","k",3),("k=5","k",5),("k=10","k",10),("全組+0.5票","jeffreys",None)]:
    mass=[];mx=[];cand=[]
    for od,b in zip(boards,base):
        q=q2(od,mode,k or 2)
        z=[cb for cb,o in od.items() if o==0]
        mass.append(sum(q[cb] for cb in z))
        ch=[abs(math.log(q[cb]/b[cb])) for cb,o in od.items() if o>0]
        mx.append(max(ch))
        cc=[abs(q[cb]/b[cb]-1) for cb,o in od.items() if 2.0<=o<=50.0]
        if cc: cand.append(max(cc))
    print(name, f"{st.median(mass)*100:.2f}%/{max(mass)*100:.2f}%", f"{st.median(mx):.4f}/{max(mx):.4f}", f"{max(cand)*100:.2f}%")
