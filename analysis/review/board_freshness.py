"""[指摘3] 締切60秒前板の鮮度（実際の板時刻が締切の何秒前か）を全レースで集める（suimen.db 読み取りのみ）。
出力: analysis/wf/board_freshness.parquet（ROOT 側）。 python3 -u board_freshness.py"""
import os, sqlite3, time
from datetime import datetime, timedelta
import pandas as pd
ROOT = os.environ.get('SUIMEN_ROOT', '/mnt/c/Users/saqya/suimen-collector')
c = sqlite3.connect(f'file:{ROOT}/suimen.db?mode=ro', uri=True, timeout=60); c.execute('pragma busy_timeout=60000')
races = c.execute("""select r.id, r.race_date, r.jcd, r.race_no, r.grade_class, r.close_at,
                     (select 1 from payout p where p.race_id=r.id and p.bet_type='3t' and p.amount is not null) has_pay
                     from race r where r.race_date>='2026-06-01' and r.race_date<='2026-12-11'""").fetchall()
rows = []; t0 = time.time()
for k, (rid, d, jcd, rno, gc, ca, hp) in enumerate(races):
    ts = [x[0] for x in c.execute("select distinct fetched_at from odds_ts where race_id=? and bet_type='3t' order by fetched_at", (rid,))]
    rec = dict(race_id=rid, race_date=d, jcd=jcd, race_no=rno, grade_class=gc, close_at=ca, has_pay=bool(hp), n_snap=len(ts),
               fresh_sec=None, first_sec=None, last_sec=None, n_pre60=0)
    if ca and ts:
        close = datetime.strptime(f"{d} {ca}", "%Y-%m-%d %H:%M") - timedelta(hours=9)
        secs = [(close - datetime.strptime(t[:19], "%Y-%m-%dT%H:%M:%S")).total_seconds() for t in ts]
        pre = [s for s in secs if s >= 60]
        rec.update(first_sec=secs[0], last_sec=secs[-1], n_pre60=len(pre), fresh_sec=min(pre) if pre else None)
    rows.append(rec)
    if k % 5000 == 0: print(k, len(races), round(time.time() - t0), flush=True)
pd.DataFrame(rows).to_parquet(f'{ROOT}/analysis/wf/board_freshness.parquet'); print('DONE', len(rows))
