"""TMQ-150 のペア成立状況（取得時刻差150秒以内の割合など）を1日分集計する。読み取りのみ。回収率は出さない。
  ./.venv/bin/python3 -u analysis/review/tmq150_timing.py <worktree> <date> [out.json]
"""
import sys, sqlite3, json
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
WT, D = sys.argv[1], sys.argv[2]
sys.path.insert(0, WT)
from ml import paper_tmq150 as pq

c = sqlite3.connect("file::memory:", uri=True); c.execute("ATTACH DATABASE 'file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro' AS prod")
now = datetime.now(timezone.utc)
rows = []
for rid, jcd, no, ca in c.execute("SELECT id, jcd, race_no, close_at FROM prod.race WHERE race_date=? AND close_at IS NOT NULL", (D,)).fetchall():
    cu = (datetime.strptime(f"{D} {ca}", "%Y-%m-%d %H:%M") - timedelta(hours=9)).replace(tzinfo=timezone.utc)
    if cu > now: continue
    r = pq.evaluate_race(c, rid)
    lead_q = (cu - pq._ts(r["q_board_at"])).total_seconds() if r.get("q_board_at") else None
    lead_3 = (cu - pq._ts(r["t3_board_at"])).total_seconds() if r.get("t3_board_at") else None
    rows.append(dict(jcd=jcd, no=no, hour=int(ca[:2]), status=r["status"], note=(r.get("note") or "")[:12] if r["status"] != "ok" else "",
                     gap=r.get("gap_sec"), lead_q=lead_q, lead_3=lead_3, bets=len(r["bets"])))
n = len(rows)
def pct(xs, ps):
    xs = sorted(x for x in xs if x is not None)
    return [round(xs[min(len(xs) - 1, int(len(xs) * p))]) for p in ps] if xs else None
has_q = [r for r in rows if r["lead_q"] is not None]
w150 = [r for r in has_q if r["gap"] is not None and r["gap"] <= 150]
out = {"date": D, "races_closed": n, "with_2f_in_window": len(has_q), "pair_within_150": len(w150),
       "rate_within_150_of_closed": round(len(w150) / n, 3) if n else None,
       "rate_within_150_of_with_2f": round(len(w150) / len(has_q), 3) if has_q else None,
       "status": dict(Counter(r["status"] for r in rows)), "skip_notes": dict(Counter(r["note"] for r in rows if r["note"])),
       "gap_q10_25_50_75_90": pct([r["gap"] for r in has_q], (0.1, 0.25, 0.5, 0.75, 0.9)),
       "lead_2f_q10_50_90": pct([r["lead_q"] for r in has_q], (0.1, 0.5, 0.9)),
       "lead_3t_q10_50_90": pct([r["lead_3"] for r in has_q], (0.1, 0.5, 0.9)),
       "bets_recorded_if_live": sum(r["bets"] for r in rows)}
for name, key in (("by_hour", "hour"), ("by_jcd", "jcd"), ("by_race_no", "no")):
    g = defaultdict(lambda: [0, 0, 0])
    for r in rows:
        g[r[key]][0] += 1; g[r[key]][1] += r["lead_q"] is not None; g[r[key]][2] += r in w150
    out[name] = {str(k): {"n": v[0], "2f": v[1], "w150": v[2]} for k, v in sorted(g.items())}
g = defaultdict(lambda: [0, 0, 0])
for r in rows:
    k = "night(>=17:00)" if r["hour"] >= 17 else "day"; g[k][0] += 1; g[k][1] += r["lead_q"] is not None; g[k][2] += r in w150
out["night_vs_day"] = {k: {"n": v[0], "2f": v[1], "w150": v[2]} for k, v in g.items()}
s = json.dumps(out, ensure_ascii=False, indent=1)
if len(sys.argv) > 3: open(sys.argv[3], "w").write(s)
print(json.dumps({k: v for k, v in out.items() if not k.startswith("by_")}, ensure_ascii=False))
