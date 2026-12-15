import sqlite3, json, statistics as stt
from datetime import datetime, timedelta, timezone
from collections import defaultdict, Counter
V={1:"桐生",2:"戸田",3:"江戸川",4:"平和島",5:"多摩川",6:"浜名湖",7:"蒲郡",8:"常滑",9:"津",10:"三国",11:"びわこ",12:"住之江",13:"尼崎",14:"鳴門",15:"丸亀",16:"児島",17:"宮島",18:"徳山",19:"下関",20:"若松",21:"芦屋",22:"福岡",23:"唐津",24:"大村"}
c=sqlite3.connect("file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro",uri=True,timeout=30); c.execute("PRAGMA busy_timeout=10000")
def ts(s):
    t=datetime.fromisoformat(s); return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
def q(v,p):
    v=sorted(v); 
    if not v: return None
    k=(len(v)-1)*p; f=int(k); return round(v[f]+(v[min(f+1,len(v)-1)]-v[f])*(k-f),1)
now=datetime.now(timezone.utc)
out={}
for d in ["2026-12-12","2026-12-13","2026-12-14","2026-12-15"]:
    R=c.execute("select id,jcd,race_no,close_at from race where race_date=? and close_at is not null order by close_at",(d,)).fetchall()
    st=Counter(); t3s=[]; t2all=[]; t2win=[]; gaps=[]; byv=defaultdict(Counter); byh=defaultdict(Counter); stop=Counter(); reasons=Counter()
    for rid,jcd,rno,ca in R:
        cu=(datetime.strptime(f"{d} {ca}","%Y-%m-%d %H:%M")-timedelta(hours=9)).replace(tzinfo=timezone.utc)
        if cu>now-timedelta(minutes=5): continue
        T=defaultdict(list)
        for bt,f in c.execute("select distinct bet_type,fetched_at from odds_ts where race_id=? and bet_type in ('3t','2f')",(rid,)):
            T[bt].append((cu-ts(f)).total_seconds())
        st["races"]+=1
        pre2=[s for s in T["2f"] if s>0]
        t2all+=pre2
        w=[s for s in pre2 if 150<=s<=270]
        w210=[s for s in pre2 if 150<=s<=210]
        t3=[s for s in T["3t"] if s>=60]; t3v=min(t3) if t3 else None
        if t3v is not None: t3s.append(t3v)
        h=int(ca[:2]); key_v=V.get(jcd,jcd)
        byv[key_v]["races"]+=1; byh[h]["races"]+=1
        if pre2: st["2f_any_pre"]+=1
        if w210: st["2f_150_210"]+=1
        if w:
            st["2f_150_270"]+=1; t2=min(w); t2win.append(t2)
        else:
            byv[key_v]["2f_miss"]+=1; byh[h]["2f_miss"]+=1
            reasons["2f板なし(締切前)" if not pre2 else ("2f早すぎ(>270秒前のみ)" if min(pre2)>270 else "2f遅すぎ(<150秒前のみ)" if max(pre2)<150 else "2f窓外")]+=1
        ok=False
        if w and t3v is not None:
            g=abs(t3v-min(w)); gaps.append(g)
            if g<=150: ok=True
            else: reasons["時刻差>150"]+=1
        if t3v is None: reasons["3t60なし"]+=1
        if ok: st["pair150"]+=1; byv[key_v]["pair"]+=1; byh[h]["pair"]+=1
        if d=="2026-12-13" and "16:01"<=ca<="16:26":
            stop["races"]+=1; stop["2f"]+=bool(w); stop["pair"]+=ok; stop["3t60"]+=t3v is not None
    n=st["races"] or 1
    out[d]={"races":st["races"],
      "2f取得率(締切前のどこか)":round(st["2f_any_pre"]/n,3),
      "2f取得率(150-270秒前)":round(st["2f_150_270"]/n,3),"2f取得率(150-210秒前)":round(st["2f_150_210"]/n,3),
      "2f欠落(150-270)":st["races"]-st["2f_150_270"],"欠落内訳":dict(reasons),
      "pair150率":round(st["pair150"]/n,3),"pair150件":st["pair150"],
      "2f板の秒前(全板)":{"n":len(t2all),"p10":q(t2all,.1),"med":q(t2all,.5),"p90":q(t2all,.9)},
      "2f窓内の板(150-270, 最新)":{"med":q(t2win,.5),"p10":q(t2win,.1),"p90":q(t2win,.9)},
      "3t60の秒前":{"n":len(t3s),"p10":q(t3s,.1),"med":q(t3s,.5),"p90":q(t3s,.9),"<=90秒":round(sum(1 for x in t3s if x<=90)/max(1,len(t3s)),3)},
      "時刻差(秒)":{"med":q(gaps,.5),"p90":q(gaps,.9)},
      "時間帯別(締切時) races/2f欠落/pair":{h:[v["races"],v["2f_miss"],v["pair"]] for h,v in sorted(byh.items())},
      "場別 races/2f欠落/pair":{k:[v["races"],v["2f_miss"],v["pair"]] for k,v in sorted(byv.items(),key=lambda x:-x[1]["2f_miss"]/max(1,x[1]["races"]))},
    }
    if stop: out[d]["停止16:01-16:26の締切レース"]=dict(stop)
# COMBO-Q8
try:
    rows=c.execute("select status,note from combo_q8_snap where race_date='2026-12-15'").fetchall()
    rc=Counter()
    for s,n in rows:
        if s!="ok":
            for x in (n or "").split("／"): rc[x.split("秒")[0] if "時刻差" in x else x]+=1
    tabs=[r[0] for r in c.execute("select name from sqlite_master where name like 'combo_q8%'")]
    out["combo_q8_2026-12-15"]={"rows":len(rows),"ok":sum(1 for s,_ in rows if s=="ok"),"除外理由":dict(rc),"tables":tabs,
      "p保存":c.execute("select count(*) from combo_q8_snap where race_date='2026-12-15' and p_json is not null").fetchone()[0],
      "distinct_sha":c.execute("select count(distinct model_sha||code_sha) from combo_q8_snap").fetchone()[0]}
except Exception as e: out["combo_q8"]=str(e)
print(json.dumps(out,ensure_ascii=False,indent=1))
