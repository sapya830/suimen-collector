import re, sqlite3
from datetime import datetime, timedelta, timezone
c=sqlite3.connect("file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro",uri=True,timeout=30); c.execute("PRAGMA busy_timeout=10000")
d="2026-12-15"; now=datetime.now(timezone.utc)
def ts(s):
    t=datetime.fromisoformat(s); return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
races={}
for rid,j,r,ca in c.execute("select id,jcd,race_no,close_at from race where race_date=? and close_at is not null",(d,)):
    cu=(datetime.strptime(f"{d} {ca}","%Y-%m-%d %H:%M")-timedelta(hours=9)).replace(tzinfo=timezone.utc)
    if cu>now-timedelta(minutes=3): continue
    races[(j,r)]=dict(rid=rid,cu=cu,h=int(ca[:2]))
pat=re.compile(r"^\[pre2tf\] (\d\d:\d\d:\d\d) (\d\d) (\d+)R\s+T\+([\d.]+)min")
sel={}
for L in open("/mnt/c/Users/saqya/suimen-collector/daily.log",encoding="utf-8",errors="replace"):
    m=pat.match(L)
    if m: sel[(int(m.group(2)),int(m.group(3)))]=float(m.group(4))*60
combo={rid:(st,note) for rid,st,note in c.execute("select race_id,status,note from combo_q8_snap where race_date=?",(d,))}
res={k:{"tmq":0,"combo_ok":0,"gapfail":0,"late":0} for k in "A B C0 C24 D24 E24".split()}; N=0; Nc=0
for k,v in races.items():
    rid,cu=v["rid"],v["cu"]
    T={}
    for bt,f in c.execute("select distinct bet_type,fetched_at from odds_ts where race_id=? and bet_type in ('3t','2f')",(rid,)):
        T.setdefault(bt,[]).append((cu-ts(f)).total_seconds())
    t3=[s for s in T.get("3t",[]) if s>=60]; t3v=min(t3) if t3 else None
    t3c=[s for s in T.get("3t",[]) if 60<=s<=180]; t3cv=min(t3c) if t3c else None
    t3b=any(240<=s<=420 for s in T.get("3t",[]))
    pre=[s for s in T.get("2f",[]) if s>0]; end=max(pre) if pre else None
    N+=1
    sims={"A":end,"B":end+30 if end else None}
    if k in sel and end:
        lag=sel[k]-end
        u=min(max(lag-12,0),24); sims["C0"]=sel[k]-12; sims["C24"]=sel[k]-12-u; sims["D24"]=sel[k]+30-12-u; sims["E24"]=sel[k]+15-12-u
    else:
        sims["C0"]=sims["C24"]=end; sims["D24"]=end+30 if end else None; sims["E24"]=end+15 if end else None
    for name,t2 in sims.items():
        ok2=t2 is not None and 150<=t2<=270
        if t2 is not None and t2<150: res[name]["late"]+=1
        if ok2 and t3v is not None and abs(t3v-t2)>150: res[name]["gapfail"]+=1
        if ok2 and t3v is not None and abs(t3v-t2)<=150: res[name]["tmq"]+=1
        if rid in combo:
            st,note=combo[rid]; other=[x for x in (note or "").split("／") if x and "2連複3分前" not in x and "時刻差" not in x]
            # 15点そろわず is kept only if a board existed in reality
            if ok2 and not other and t3cv is not None and abs(t3cv-t2)<=150: res[name]["combo_ok"]+=1
    if rid in combo: Nc+=1
print("races",N,"combo rows",Nc)
for k,v in res.items(): print(k,"TMQ窓内&差150以内",v["tmq"],round(v["tmq"]/N,3),"COMBO除外なし",v["combo_ok"],"欠測率",round(1-v["combo_ok"]/max(Nc,1),3),"遅すぎ",v["late"],"差>150",v["gapfail"])
