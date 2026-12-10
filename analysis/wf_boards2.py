"""Step2用: boards.npz のレースについて、締切 5分前/15分前/最初 のオッズ板と直前情報を抽出。"""
import sqlite3, time
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np, pandas as pd
import sys; sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ml.trifecta import COMBOS
OUT = Path("analysis/wf"); T0=time.time()
z = np.load(OUT/"boards.npz", allow_pickle=True); rid = z["rid"]
conn = sqlite3.connect("file:suimen.db?mode=ro", uri=True)
cidx = {c:i for i,c in enumerate(COMBOS)}
race = pd.read_sql_query("select id race_id, race_date, close_at from race where race_date>='2026-07-01'", conn).set_index("race_id")
O5=np.full((len(rid),120),np.nan); O15=O5.copy(); O0=O5.copy(); lag=np.full((len(rid),3),np.nan)
def board(r,t):
    o=np.full(120,np.nan)
    for c,v in conn.execute("select combo,odds from odds_ts where race_id=? and bet_type='3t' and fetched_at=?",(r,t)):
        if c in cidx and v: o[cidx[c]]=v
    return o
for k,r in enumerate(rid):
    r=int(r); rd=race.loc[r]
    cu=datetime.strptime(f"{rd.race_date} {rd.close_at}","%Y-%m-%d %H:%M")-timedelta(hours=9)
    ts=[x[0] for x in conn.execute("select distinct fetched_at from odds_ts where race_id=? and bet_type='3t' order by fetched_at",(r,))]
    for j,(sec,arr) in enumerate([(300,O5),(900,O15)]):
        lim=(cu-timedelta(seconds=sec)).strftime("%Y-%m-%dT%H:%M:%S")
        pre=[t for t in ts if t[:19]<=lim]
        if pre:
            arr[k]=board(r,pre[-1]); lag[k,j]=(cu-datetime.strptime(pre[-1][:19],"%Y-%m-%dT%H:%M:%S")).total_seconds()
    O0[k]=board(r,ts[0]); lag[k,2]=(cu-datetime.strptime(ts[0][:19],"%Y-%m-%dT%H:%M:%S")).total_seconds()
    if k%3000==0: print(f"[{time.time()-T0:.0f}s]",k,flush=True)
np.savez_compressed(OUT/"boards2.npz", rid=rid, O5=O5, O15=O15, O0=O0, lag=lag)
ids=",".join(map(str,map(int,rid)))
be=pd.read_sql_query(f"select race_id,lane,exhibition,tilt,weight_kg,ex_course,ex_st from before_entry where race_id in ({ids})",conn)
bi=pd.read_sql_query(f"select race_id,wind_speed_m,wind_dir_code,wave_cm,temp_c,water_temp_c from before_info where race_id in ({ids})",conn)
be.to_parquet(OUT/"before_entry.parquet"); bi.to_parquet(OUT/"before_info.parquet")
print("DONE",len(be),len(bi),flush=True)
