"""/races/{id}/suimen の遅さの内訳を測る（読み取りのみ）。2026-12-10"""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from collector.db import connect
rid = int(sys.argv[1])
conn = connect()
def t(label, sql, args=()):
    t0 = time.time(); r = conn.execute(sql, args).fetchall(); print(f"{label}: {time.time()-t0:.2f}s rows={len(r)}", flush=True); return r
regs = [r[0] for r in conn.execute("SELECT reg_no FROM program_entry WHERE race_id=?", (rid,))]
print("plan nige:", conn.execute("EXPLAIN QUERY PLAN SELECT COUNT(*) FROM result WHERE reg_no=? AND kimarite='逃げ'", (regs[0],)).fetchall())
print("plan rcs:", conn.execute("EXPLAIN QUERY PLAN SELECT SUM(entries) FROM racer_course_stats WHERE reg_no=?", (regs[0],)).fetchall())
t("boats join", """SELECT pe.lane FROM program_entry pe LEFT JOIN racer r ON r.reg_no=pe.reg_no
   LEFT JOIN racer_course_stats rcs ON rcs.reg_no=pe.reg_no AND rcs.course=pe.lane
   LEFT JOIN before_entry be ON be.race_id=pe.race_id AND be.lane=pe.lane
   LEFT JOIN result res ON res.race_id=pe.race_id AND res.lane=pe.lane WHERE pe.race_id=?""", (rid,))
for g in regs[:2]:
    t(f"rcs agg {g}", "SELECT SUM(entries) FROM racer_course_stats WHERE reg_no=?", (g,))
    t(f"nige {g}", "SELECT COUNT(*) FROM result WHERE reg_no=? AND kimarite='逃げ'", (g,))
print("indexes result:", conn.execute("SELECT name, sql FROM sqlite_master WHERE type='index' AND tbl_name='result'").fetchall())
print("result rows:", conn.execute("SELECT COUNT(*) FROM result").fetchone())
t0 = time.time()
from api.server import _setsu_ex_rank_avg
r = conn.execute("SELECT jcd, race_date FROM race WHERE id=?", (rid,)).fetchone()
_setsu_ex_rank_avg(r[0], r[1], rid); print(f"setsu: {time.time()-t0:.2f}s")
t0 = time.time()
from collector.tide import get_tide_state
from datetime import datetime
try: get_tide_state(r[0], datetime.now())
except Exception as e: print("tide err", e)
print(f"tide: {time.time()-t0:.2f}s")
