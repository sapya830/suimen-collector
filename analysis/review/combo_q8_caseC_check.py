import re, sqlite3
from datetime import datetime, timedelta, timezone
from collections import Counter, defaultdict
c=sqlite3.connect("file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro",uri=True,timeout=60); c.execute("PRAGMA busy_timeout=10000")
def ts(s):
    t=datetime.fromisoformat(s); return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
d="2026-12-15"; now=datetime.now(timezone.utc)
log=open("/mnt/c/Users/saqya/suimen-collector/daily.log",encoding="utf-8",errors="replace").read().splitlines()
pat=re.compile(r"^\[(\w+)\] (\d\d:\d\d:\d\d) (\d\d) (\d+)R\s+T([+-][\d.]+)min.*?(?:([\d.]+)s)?$")
sel={}; skips=0; busy=defaultdict(float); pages=Counter()
for L in log:
    if L.startswith("[pre2tf]") and "skip" in L: skips+=1
    m=pat.match(L)
    if not m: continue
    kind,hms,j,r,T,dur=m.groups()
    h=int(hms[:2]); pages[(h,kind)]+=1
    if dur: busy[h]+=float(dur)
    if kind=="pre2tf": sel[(int(j),int(r))]=float(T)*60
print("pre2tf skip lines",skips)
print("busy sec/hour (logged poll+pre2tf durations)",{h:round(v) for h,v in sorted(busy.items())})
print("pages/hour",{h:sum(v for (hh,k),v in pages.items() if hh==h) for h in sorted(set(h for h,_ in pages))})
N=0; R=Counter(); nosel=Counter()
closes=[]
for rid,j,rno,ca in c.execute("select id,jcd,race_no,close_at from race where race_date=? and close_at is not null",(d,)).fetchall():
    cu=(datetime.strptime(f"{d} {ca}","%Y-%m-%d %H:%M")-timedelta(hours=9)).replace(tzinfo=timezone.utc)
    if cu>now-timedelta(minutes=5): continue
    closes.append(cu); N+=1
    B={}
    for bt,f in c.execute("select distinct bet_type,fetched_at from odds_ts where race_id=? and bet_type in ('3t','2f')",(rid,)):
        B.setdefault(bt,[]).append(((cu-ts(f)).total_seconds(),f))
    t3any=[x for x in B.get("3t",[]) if x[0]>=60]; t3any=min(t3any)[0] if t3any else None
    t3c=[x for x in B.get("3t",[]) if 60<=x[0]<=180]; t3c=min(t3c)[0] if t3c else None
    t3b=any(240<=x[0]<=420 for x in B.get("3t",[]))
    pre=[x for x in B.get("2f",[]) if x[0]>0]; end=max(pre,key=lambda x:-x[0]) if pre else None
    k=(j,rno)
    if k in sel and end: t2s=sel[k]-12   # case C, optimistic (no urgent pages)
    elif end: t2s=end[0]
    else: t2s=None
    if k not in sel: nosel["2f未選択"]+=1
    n0=nn=None
    if end:
        vals=[o for (o,) in c.execute("select odds from odds_ts where race_id=? and bet_type='2f' and fetched_at=?",(rid,end[1]))]
        n0=sum(1 for o in vals if o is not None and o==0); nn=sum(1 for o in vals if o is None)+(15-len(vals))
    inw = t2s is not None and 150<=t2s<=270
    # TMQ condition (as in TMQ sim): window + |t3any - t2|<=150
    tmq = inw and t3any is not None and abs(t3any-t2s)<=150
    R["TMQ条件OK"]+=tmq
    # COMBO v2 reasons (first cause)
    if not inw: R["C:2f窓外/板なし"]+=1
    elif t3c is None: R["C:t3(60-180)なし"]+=1
    elif not t3b: R["C:t3p(240-420)なし"]+=1
    elif abs(t3c-t2s)>150: R["C:差>150"]+=1
    elif nn: R["C:数値でない組"]+=1
    elif n0>=5: R["C:n0>=5"]+=1
    else: R["C:v2除外なし"]+=1
    if inw and n0: R["(参考)v1なら0.0で除外"]+=1
print("races",N, {k:(v,round(v/N,3)) for k,v in sorted(R.items())}, dict(nosel))
# simultaneity: for each race, number of other races whose [close-210,close-150] window overlaps
cs=sorted(closes); ov=Counter()
for x in cs:
    n=sum(1 for y in cs if y is not x and abs((y-x).total_seconds())<60)
    ov[min(n,3)]+=1
print("other races with window overlapping (close within 60s):",dict(sorted(ov.items())))
