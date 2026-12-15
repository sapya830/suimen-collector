import re, sqlite3, statistics as stt
from datetime import datetime, timedelta, timezone
from collections import Counter, defaultdict
c=sqlite3.connect("file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro",uri=True,timeout=60); c.execute("PRAGMA busy_timeout=10000")
def ts(s):
    t=datetime.fromisoformat(s); return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
d="2026-12-15"
log=open("/mnt/c/Users/saqya/suimen-collector/daily.log",encoding="utf-8",errors="replace").read().splitlines()
pat=re.compile(r"^\[(\w+)\] (\d\d:\d\d:\d\d) (\d\d) (\d+)R\s+T([+-][\d.]+)min")
pat2=re.compile(r"^\[(\w+)\] (\d\d:\d\d:\d\d)")
ev=[]; sel={}; kinds=Counter()
for L in log:
    m=pat2.match(L)
    if not m: continue
    t=datetime.strptime(d+" "+m.group(2),"%Y-%m-%d %H:%M:%S"); ev.append((t,m.group(1))); kinds[m.group(1)]+=1
    m=pat.match(L)
    if m and m.group(1)=="pre2tf": sel[(int(m.group(3)),int(m.group(4)))]=float(m.group(5))*60
print("log events by kind",dict(kinds), "first",ev[0][0].time(),"last",ev[-1][0].time())
# hourly pages (all kinds that are page fetches)
ph=Counter(t.hour for t,k in ev if k in("poll","pre2tf","before","final","result","backlog"))
print("pages/hour",dict(sorted(ph.items())), "total",sum(ph.values()))
# gaps between consecutive events -> proxy loop
N=0; R=Counter(); nsel_pages=[]; sel_pages=[]; t3p_gap=[]; hourmiss=defaultdict(Counter)
for rid,j,rno,ca in c.execute("select id,jcd,race_no,close_at from race where race_date=? and close_at is not null",(d,)).fetchall():
    cl=datetime.strptime(f"{d} {ca}","%Y-%m-%d %H:%M"); cu=(cl-timedelta(hours=9)).replace(tzinfo=timezone.utc)
    N+=1; h=cl.hour
    B={}
    for bt,f in c.execute("select distinct bet_type,fetched_at from odds_ts where race_id=? and bet_type in ('3t','2f')",(rid,)):
        B.setdefault(bt,[]).append(((cu-ts(f)).total_seconds(),f))
    s3=sorted(x[0] for x in B.get("3t",[]))
    t3c=[x for x in s3 if 60<=x<=180]; t3b=[x for x in s3 if 240<=x<=420]
    pre=[x for x in B.get("2f",[]) if x[0]>0]; end=min(pre) if pre else None
    selected=(j,rno) in sel
    npg=sum(1 for t,k in ev if cl-timedelta(seconds=210)<=t<=cl-timedelta(seconds=150) and k in("poll","pre2tf","before","final","result","backlog"))
    (sel_pages if selected else nsel_pages).append(npg)
    n0=nn=0
    if end:
        vals=[o for (o,) in c.execute("select odds from odds_ts where race_id=? and bet_type='2f' and fetched_at=?",(rid,end[1]))]
        n0=sum(1 for o in vals if o==0); nn=sum(1 for o in vals if o is None)+(15-len(vals))
    if not t3b:
        # largest gap between consecutive 3t boards covering 420..240
        before=[x for x in s3 if x>420]; after=[x for x in s3 if x<240]
        t3p_gap.append((min(before) if before else None, max(after) if after else None))
    reasons=[]
    if not selected: reasons.append("2f未選択")
    if not t3c: reasons.append("t3なし")
    if not t3b: reasons.append("t3'なし")
    if n0>=5: reasons.append("n0>=5")
    if nn: reasons.append("数値でない")
    R[tuple(reasons)]+=1
    for r in reasons: hourmiss[h][r]+=1
    hourmiss[h]["races"]+=1
print("races",N)
for k,v in R.most_common(): print(" ",v,k)
print("pages logged in the 210-150s window: not-selected med",stt.median(nsel_pages) if nsel_pages else None,"selected med",stt.median(sel_pages))
print("t3' missing: (last board before 420s, first board after 240s) examples",t3p_gap[:12])
print("by hour",{h:dict(v) for h,v in sorted(hourmiss.items())})
