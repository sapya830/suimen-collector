"""バックテスト用の追加データ。
1) 本番DBで結果・払戻が欠けていたレース（オッズ板はあり）を Open API の結果で補い、boards と同じ形式で保存 → analysis/opendata/extra_boards.npz
2) 全対象レース（既存 boards ＋ 補完分）の直前情報（本番DB）と Open API の追加項目 → analysis/opendata/feat_*.parquet
本番DBは読み取りのみ。"""
import sqlite3, sys, time
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ml.trifecta import COMBOS
W = Path("analysis/wf"); OD = Path("analysis/opendata"); T0 = time.time()
cidx = {c: i for i, c in enumerate(COMBOS)}
z = np.load(W / "boards.npz", allow_pickle=True); base_rid = set(z["rid"].astype(int).tolist())
c = sqlite3.connect("file:suimen.db?mode=ro", uri=True, timeout=60); c.execute("PRAGMA busy_timeout=60000")
c.execute("ATTACH 'file:analysis/opendata/opendata.db?mode=ro' AS o")
m = pd.read_sql_query("""SELECT r.id sid, x.id oid, r.race_date, r.close_at FROM race r JOIN o.race x ON x.race_date=r.race_date AND x.jcd=r.jcd AND x.race_no=r.race_no
  WHERE r.race_date BETWEEN '2026-07-13' AND '2026-12-08'""", c)
paid_s = set(x[0] for x in c.execute("SELECT race_id FROM payout WHERE bet_type='3t' AND amount IS NOT NULL AND race_id IN (SELECT id FROM race WHERE race_date>='2026-07-01')"))
op = pd.read_sql_query("SELECT race_id oid, combo, amount, seq FROM o.payout WHERE bet_type='3t'", c)
op1 = op[op.seq == 0].set_index("oid"); multi = set(op[op.seq > 0].oid)
cand = m[~m.sid.isin(base_rid) & ~m.sid.isin(paid_s) & m.oid.isin(op1.index) & ~m.oid.isin(multi) & m.close_at.notna()]
print("candidates", len(cand), flush=True)
def board(r, t):
    o = np.full(120, np.nan)
    for cc, v in c.execute("SELECT combo, odds FROM odds_ts WHERE race_id=? AND bet_type='3t' AND fetched_at=?", (r, t)):
        if cc in cidx and v: o[cidx[cc]] = v
    return o
rows = []
for k, r in enumerate(cand.itertuples()):
    pay = op1.loc[r.oid]
    if pay.amount is None or pd.isna(pay.amount) or pay.combo not in cidx: continue
    ts = [x[0] for x in c.execute("SELECT DISTINCT fetched_at FROM odds_ts WHERE race_id=? AND bet_type='3t' ORDER BY fetched_at", (r.sid,))]
    if not ts: continue
    cu = datetime.strptime(f"{r.race_date} {r.close_at}", "%Y-%m-%d %H:%M") - timedelta(hours=9)
    def last_before(sec):
        lim = (cu - timedelta(seconds=sec)).strftime("%Y-%m-%dT%H:%M:%S"); p = [t for t in ts if t[:19] <= lim]
        return p[-1] if p else None
    t60 = last_before(60)
    if t60 is None: continue
    t5, t15 = last_before(300), last_before(900)
    nan = np.full(120, np.nan)
    rows.append((r.sid, r.race_date, board(r.sid, t60), board(r.sid, ts[-1]), board(r.sid, t5) if t5 else nan, board(r.sid, t15) if t15 else nan,
                 board(r.sid, ts[0]), cidx[pay.combo], float(pay.amount)))
    if k % 500 == 0: print(f"[{time.time()-T0:.0f}s]", k, len(rows), flush=True)
rid = np.array([x[0] for x in rows]); dates = np.array([x[1] for x in rows])
S = lambda i: np.stack([x[i] for x in rows])
np.savez_compressed(OD / "extra_boards.npz", rid=rid, dates=dates, O60=S(2), OF=S(3), O5=S(4), O15=S(5), O0=S(6),
                    win=np.array([x[7] for x in rows]), amt=np.array([x[8] for x in rows]))
print("extra races", len(rid), flush=True)
allr = sorted(base_rid | set(rid.tolist())); ids = ",".join(map(str, allr))
mm = m.set_index("sid").loc[allr, "oid"]
pd.read_sql_query(f"SELECT race_id,lane,exhibition,tilt,weight_kg,ex_course,ex_st FROM before_entry WHERE race_id IN ({ids})", c).to_parquet(OD / "feat_before_entry.parquet")
pd.read_sql_query(f"SELECT race_id,wind_speed_m,wind_dir_code,wave_cm,temp_c,water_temp_c FROM before_info WHERE race_id IN ({ids})", c).to_parquet(OD / "feat_before_info.parquet")
oids = ",".join(map(str, mm.values)); back = pd.Series(mm.index, index=mm.values)
pe = pd.read_sql_query(f"""SELECT p.race_id oid, p.lane, p.f_count, p.l_count, p.avg_st, p.nat_top3, p.loc_top3, p.motor_top3, p.boat_top3, p.motor_top2, p.nat_win,
  b.weight_adj, b.new_propeller, b.parts, b.parts_count, x.day_number, x.grade_number, x.distance_m
  FROM o.program_entry p LEFT JOIN o.before_entry b ON b.race_id=p.race_id AND b.lane=p.lane JOIN o.race x ON x.id=p.race_id WHERE p.race_id IN ({oids})""", c)
pe["race_id"] = back.loc[pe.oid].values
res = pd.read_sql_query(f"SELECT race_id oid, lane, place_number FROM o.result WHERE race_id IN ({oids})", c); res["race_id"] = back.loc[res.oid].values
pe.to_parquet(OD / "feat_api.parquet"); res.to_parquet(OD / "api_result.parquet")
print("DONE", len(pe), f"{time.time()-T0:.0f}s", flush=True)
