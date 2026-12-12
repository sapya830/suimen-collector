"""TMQ-150 収集状況の1日集計（12/13 Muse 依頼の5項目）。読み取りのみ。回収率は出さない。
  ./.venv/bin/python3 -u analysis/review/tmq150_day_report.py <worktree> <date> [out.json]
"""
import sys, sqlite3, json
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
WT, D = sys.argv[1], sys.argv[2]
sys.path.insert(0, WT)
from ml import paper_tmq150 as pq

c = sqlite3.connect("file::memory:", uri=True)
c.execute("ATTACH DATABASE 'file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro' AS prod")
now = datetime.now(timezone.utc)


def q(xs, ps=(0.1, 0.25, 0.5, 0.75, 0.9)):
    xs = sorted(x for x in xs if x is not None)
    return {f"p{int(p*100)}": round(xs[min(len(xs) - 1, int(len(xs) * p))]) for p in ps} | {"n": len(xs)} if xs else {"n": 0}


def band(h, m):
    t = h * 60 + m
    return "morning(<10:30)" if t < 630 else ("night(>=17:00)" if t >= 1020 else "normal")


rows = []
for rid, jcd, no, ca in c.execute("SELECT id, jcd, race_no, close_at FROM prod.race WHERE race_date=? AND close_at IS NOT NULL", (D,)).fetchall():
    cu = (datetime.strptime(f"{D} {ca}", "%Y-%m-%d %H:%M") - timedelta(hours=9)).replace(tzinfo=timezone.utc)
    if cu > now:
        continue
    r = pq.evaluate_race(c, rid)
    # 2連複の締切前スナップショット（窓の外も含む）と3連単60秒前板
    pre2 = sorted((cu - pq._ts(t)).total_seconds() for (t,) in c.execute(
        "SELECT DISTINCT fetched_at FROM odds_ts WHERE race_id=? AND bet_type='2f'", (rid,)) if pq._ts(t) < cu)
    t3 = [(cu - pq._ts(t)).total_seconds() for (t,) in c.execute(
        "SELECT DISTINCT fetched_at FROM odds_ts WHERE race_id=? AND bet_type='3t'", (rid,))]
    t3 = [x for x in t3 if x >= 60]
    note = r.get("note") or ""
    if not pre2:
        miss = "締切前の2連複板なし"
    elif r.get("q_board_at") is None and r["status"] == "skip" and "2連複板なし" in note:
        miss = "窓(150〜270秒前)の外だけ"
    elif note.startswith("2連複"):
        miss = "2連複15点そろわず"
    else:
        miss = None
    rows.append(dict(jcd=jcd, no=no, band=band(int(ca[:2]), int(ca[3:])), hour=int(ca[:2]),
                     status=r["status"], note=note[:14] if r["status"] != "ok" else "",
                     gap=r.get("gap_sec"), lead_q=(cu - pq._ts(r["q_board_at"])).total_seconds() if r.get("q_board_at") else None,
                     lead_q_any=pre2[0] if pre2 else None, lead_3=min(t3) if t3 else None, miss=miss,
                     w150=r.get("gap_sec") is not None and r["gap_sec"] <= 150))
n = len(rows)
has_q = [r for r in rows if r["lead_q"] is not None]
out = {"date": D, "races_closed": n,
       "1_within150": {"n": sum(r["w150"] for r in rows), "rate_of_all": round(sum(r["w150"] for r in rows) / n, 3),
                       "rate_of_with_2f_in_window": round(sum(r["w150"] for r in has_q) / len(has_q), 3) if has_q else None,
                       "gap_sec": q([r["gap"] for r in has_q])},
       "2_lead_2f_sec_in_window": q([r["lead_q"] for r in has_q]),
       "2b_lead_2f_sec_any_preclose_latest": q([r["lead_q_any"] for r in rows]),
       "3_lead_3t60_sec": q([r["lead_3"] for r in rows]),
       "5_missing_2f": dict(Counter(r["miss"] for r in rows if r["miss"])),
       "status": dict(Counter(r["status"] for r in rows)),
       "skip_notes": dict(Counter(r["note"] for r in rows if r["note"]))}
for name, key in (("4_by_band", "band"), ("4_by_hour", "hour"), ("4_by_jcd", "jcd")):
    g = defaultdict(list)
    for r in rows: g[r[key]].append(r)
    out[name] = {str(k): {"n": len(v), "2f_in_window": sum(x["lead_q"] is not None for x in v), "w150": sum(x["w150"] for x in v),
                          "rate": round(sum(x["w150"] for x in v) / len(v), 2),
                          "lead2f_med": q([x["lead_q"] for x in v], (0.5,)).get("p50"),
                          "lead3t_med": q([x["lead_3"] for x in v], (0.5,)).get("p50"),
                          "lead3t_p90": q([x["lead_3"] for x in v], (0.9,)).get("p90")} for k, v in sorted(g.items())}
s = json.dumps(out, ensure_ascii=False, indent=1)
if len(sys.argv) > 3: open(sys.argv[3], "w").write(s)
print(s)
