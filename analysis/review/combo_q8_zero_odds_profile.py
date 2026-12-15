import sqlite3
from datetime import datetime, timedelta, timezone
from collections import Counter, defaultdict
c=sqlite3.connect("file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro",uri=True,timeout=30); c.execute("PRAGMA busy_timeout=10000")
def ts(s):
    t=datetime.fromisoformat(s); return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
now=datetime.now(timezone.utc)
V={1:"桐生",2:"戸田",3:"江戸川",4:"平和島",5:"多摩川",6:"浜名湖",7:"蒲郡",8:"常滑",9:"津",10:"三国",11:"びわこ",12:"住之江",13:"尼崎",14:"鳴門",15:"丸亀",16:"児島",17:"宮島",18:"徳山",19:"下関",20:"若松",21:"芦屋",22:"福岡",23:"唐津",24:"大村"}
boards=0; zb=0; zc=Counter(); nz=Counter(); byh=defaultdict(Counter); byv=defaultdict(Counter); bysec=defaultdict(Counter); finalzero=0; scratched=0; fav=defaultdict(list)
lane_in=Counter(); examples=[]
for d in ["2026-12-12","2026-12-13","2026-12-14","2026-12-15"]:
  for rid,j,ca in c.execute("select id,jcd,close_at from race where race_date=? and close_at is not null",(d,)).fetchall():
    cu=(datetime.strptime(f"{d} {ca}","%Y-%m-%d %H:%M")-timedelta(hours=9)).replace(tzinfo=timezone.utc)
    if cu>now-timedelta(minutes=5): continue
    fs=[f for (f,) in c.execute("select distinct fetched_at from odds_ts where race_id=? and bet_type='2f'",(rid,))]
    pre=[((cu-ts(f)).total_seconds(),f) for f in fs]
    win=[x for x in pre if 0<x[0]<=400]
    post=[x for x in pre if x[0]<=0]
    for s,f in win:
        rows=c.execute("select combo,odds from odds_ts where race_id=? and bet_type='2f' and fetched_at=?",(rid,f)).fetchall()
        z=[cb for cb,o in rows if not (o and o>0)]
        boards+=1; h=int(ca[:2]); b=int(s//30*30)
        byh[h]["b"]+=1; byv[V[j]]["b"]+=1; bysec[b]["b"]+=1
        if z:
            zb+=1; nz[len(z)]+=1; byh[h]["z"]+=1; byv[V[j]]["z"]+=1; bysec[b]["z"]+=1
            for cb in z: zc[cb]+=1; [lane_in.update([x]) for x in cb.split("-")]
            # final board zero?
            if post:
                f2=max(post)[1]
                fz=c.execute("select count(*) from odds_ts where race_id=? and bet_type='2f' and fetched_at=? and not odds>0",(rid,f2)).fetchone()[0]
                if fz: finalzero+=1
            r=c.execute("select count(*) from race_result where race_id=?",(rid,)).fetchone()[0] if c.execute("select 1 from sqlite_master where name='race_result'").fetchone() else None
            if len(examples)<8: examples.append((d,ca,V[j],round(s),z, "post_zero" if post else "no_post"))
        # favourite: min odds on board
        mo=min([o for _,o in rows if o and o>0] or [0])
        fav["z" if z else "nz"].append(mo)
print("2f boards (0-400s pre-close)",boards,"with zero",zb,round(zb/max(boards,1),3))
print("zeros per board",dict(nz))
print("zero combos top",zc.most_common(10))
print("lanes in zero combos",dict(sorted(lane_in.items())))
print("final board also zero (scratch-like)",finalzero)
print("by hour",{h:(v["b"],v["z"]) for h,v in sorted(byh.items())})
print("by sec-before (30s bins)",{k:(v["b"],v["z"]) for k,v in sorted(bysec.items())})
print("by venue",sorted(((k,v["b"],v["z"]) for k,v in byv.items()),key=lambda x:-x[2]/x[1])[:8])
import statistics as st
for k,v in fav.items(): print("min odds",k,len(v),"median",st.median(v) if v else None)
for e in examples: print(e)
