"""CLV検証用：3連単の板を4判断時刻（締切30分前・10分前・3分前・60秒前）と確定で抜き出す（読み取りのみ、月ごとに保存）。
各判断時刻では、その時刻以前の最後のスナップショットだけを使う（wf_baseline と同じ文字列比較 fetched_at[:19] <= 締切−τ のUTC）。
確定板は wf_baseline と同じく最後のスナップショット。払戻は payout の 3t。
実行（main のディレクトリで）: ./.venv/bin/python3 -u <this> 2026-07
出力: analysis/wf/clv/boards_<YYYY-MM>.npz
"""
import sqlite3, sys, time
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, "/mnt/c/Users/saqya/suimen-collector")
from ml.trifecta import COMBOS

MON = sys.argv[1]
TAUS = [1800, 600, 180, 60]
OUT = Path("analysis/wf/clv"); OUT.mkdir(parents=True, exist_ok=True)
T0 = time.time()
conn = sqlite3.connect("file:suimen.db?mode=ro", uri=True, timeout=60); conn.execute("PRAGMA busy_timeout=60000")
lo = max(f"{MON}-01", "2026-07-13")
hi = (datetime.strptime(f"{MON}-01", "%Y-%m-%d") + timedelta(days=32)).strftime("%Y-%m-01")
hi = min(hi, "2026-12-12")
race = pd.read_sql_query("select id race_id, race_date, jcd, race_no, close_at from race where race_date>=? and race_date<? and close_at is not null",
                         conn, params=(lo, hi))
pay = pd.read_sql_query("select race_id, combo, amount from payout where bet_type='3t' and race_id in (select id from race where race_date>=? and race_date<?)",
                        conn, params=(lo, hi)).dropna().drop_duplicates("race_id").set_index("race_id")
cidx = {c: i for i, c in enumerate(COMBOS)}
rows = []
for r in race.itertuples():
    if r.race_id not in pay.index:
        continue
    ts = [x[0] for x in conn.execute("select distinct fetched_at from odds_ts where race_id=? and bet_type='3t' order by fetched_at", (r.race_id,))]
    if not ts:
        continue
    cu = datetime.strptime(f"{r.race_date} {r.close_at}", "%Y-%m-%d %H:%M") - timedelta(hours=9)
    def board(t):
        o = np.full(120, np.nan)
        if t is None:
            return o
        for c, v in conn.execute("select combo, odds from odds_ts where race_id=? and bet_type='3t' and fetched_at=?", (r.race_id, t)):
            if c in cidx and v:
                o[cidx[c]] = v
        return o
    bs, lead = [], []
    for tau in TAUS:
        lim = (cu - timedelta(seconds=tau)).strftime("%Y-%m-%dT%H:%M:%S")
        pre = [t for t in ts if t[:19] <= lim]
        t = pre[-1] if pre else None
        bs.append(board(t))
        lead.append((cu - datetime.strptime(t[:19], "%Y-%m-%dT%H:%M:%S")).total_seconds() if t else np.nan)
    bs.append(board(ts[-1]))
    rows.append((r.race_id, r.race_date, r.jcd, r.race_no, r.close_at, np.stack(bs), lead, pay.loc[r.race_id, "combo"], pay.loc[r.race_id, "amount"]))
np.savez_compressed(OUT / f"boards_{MON}.npz",
                    rid=np.array([x[0] for x in rows]), dates=np.array([x[1] for x in rows]), jcd=np.array([x[2] for x in rows]),
                    rno=np.array([x[3] for x in rows]), close=np.array([x[4] for x in rows]),
                    B=np.stack([x[5] for x in rows]).astype(np.float32), lead=np.array([x[6] for x in rows], float),
                    win=np.array([cidx.get(x[7], -1) for x in rows]), amt=np.array([x[8] for x in rows], float))
print(MON, "races", len(rows), f"{time.time()-T0:.0f}s", flush=True)
