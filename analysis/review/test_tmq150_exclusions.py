"""TMQ-150 の O^Q 帯（3.0〜25.0）と1セル支配（1/2超）の除外を明示的に確認する。一時DBのみ（本番DB不使用）。
  ./.venv/bin/python3 -u analysis/review/test_tmq150_exclusions.py <worktree> <t2.db>
(1) 合成板で境界値: 1-2 の O^Q を 2.9/3.0/25.0/25.1 にし、他の条件を十分満たす状態で採否を見る。
(2) 合成板で1セル支配: E_12 の1点が8点和の 1/2 ちょうど / 1/2 超 のときの採否。
(3) test_paper_tmq150 の T2 一時DB（12/11 実データ＋2連複板の時刻付け替え）で、各除外に当たった組の数と、その組が記録されていないこと。
"""
import sys, sqlite3, itertools, json
from datetime import datetime, timedelta, timezone
WT, T2 = sys.argv[1], sys.argv[2]
sys.path.insert(0, WT)
from ml import paper_tmq150 as pq

CLOSE = datetime(2026, 12, 12, 3, 0, tzinfo=timezone.utc)
T3 = (CLOSE - timedelta(seconds=90)).isoformat(); TQ = (CLOSE - timedelta(seconds=200)).isoformat()
PERMS = list(itertools.permutations(range(1, 7), 3))


def mkdb(ot: dict, oq: dict):
    c = sqlite3.connect(":memory:")
    c.executescript("""CREATE TABLE race(id INTEGER, race_date TEXT, close_at TEXT);
      CREATE TABLE program_entry(race_id INTEGER, lane INTEGER);
      CREATE TABLE odds_ts(id INTEGER PRIMARY KEY, race_id INTEGER, bet_type TEXT, combo TEXT, odds REAL, fetched_at TEXT);""")
    c.execute("INSERT INTO race VALUES(1,'2026-12-12','12:00')")
    c.executemany("INSERT INTO program_entry VALUES(1,?)", [(l,) for l in range(1, 7)])
    c.executemany("INSERT INTO odds_ts(race_id,bet_type,combo,odds,fetched_at) VALUES(1,'3t',?,?,?)", [(k, v, T3) for k, v in ot.items()])
    c.executemany("INSERT INTO odds_ts(race_id,bet_type,combo,odds,fetched_at) VALUES(1,'2f',?,?,?)", [(k, v, TQ) for k, v in oq.items()])
    return c


def base_t3(w12=None):
    """控除25%（Σ1/O≒4/3）で、1-2 が1・2着の8点の確率を大きめにした3連単板（0.1刻みに切り捨て）。"""
    raw = {}
    for a, b, d in PERMS:
        raw[(a, b, d)] = (w12 or {}).get((a, b, d), 12.0 if {a, b} == {1, 2} else 1.0)
    z = sum(raw.values())
    return {f"{a}-{b}-{d}": max(1.0, int(z / v * 0.75 * 10) / 10) for (a, b, d), v in raw.items()}


out = {}
# (1) O^Q 境界値。1-2 の p_- は約0.46 なので O^Q=2.9 でも閾値は超える。 p_-×(O−0.1) は 1.08 を大きく超える
ot = base_t3()
for oq12 in (2.9, 3.0, 25.0, 25.1):
    oq = {f"{a}-{b}": 50.0 for a, b in itertools.combinations(range(1, 7), 2)}
    oq["1-2"] = oq12
    r = pq.evaluate_race(mkdb(ot, oq), 1)
    pm = None
    out[f"O^Q={oq12}"] = {"status": r["status"], "note": r.get("note") if r["status"] != "ok" else None,
                         "recorded_1-2": any(b["combo"] == "1-2" for b in r["bets"])}
# (2) 1セル支配：E_12 のうち 1-2-3 を重くし、1/O で見た比率が 1/2 以下 / 超 の2通り
for label, w in (("share≈0.49", 7 * 0.96), ("share≈0.53", 7 * 1.12)):
    wt = {(a, b, d): 1.0 for a, b, d in PERMS if {a, b} == {1, 2}}
    wt[(1, 2, 3)] = w
    wt = {k: v * 12.0 for k, v in wt.items()}
    ot2 = base_t3(wt)
    ks = [k for k in ot2 if set(k.split("-")[:2]) == {"1", "2"}]
    share = max(1 / ot2[k] for k in ks) / sum(1 / ot2[k] for k in ks)
    oq = {f"{a}-{b}": 50.0 for a, b in itertools.combinations(range(1, 7), 2)}; oq["1-2"] = 10.0
    r = pq.evaluate_race(mkdb(ot2, oq), 1)
    out[label] = {"share_measured": round(share, 4), "status": r["status"], "note": r.get("note") if r["status"] != "ok" else None,
                  "recorded_1-2": any(b["combo"] == "1-2" for b in r["bets"])}

# (3) 実データ（T2 一時DB）での除外件数
c = sqlite3.connect(T2)
c.execute("CREATE INDEX IF NOT EXISTS ix_t2_odds ON odds_ts(race_id, bet_type, fetched_at)")  # 一時DBのみ
print(json.dumps({k: v for k, v in out.items()}, ensure_ascii=False), flush=True)
cnt = {"pairs_checked": 0, "oq_lt3": 0, "oq_gt25": 0, "dominance": 0, "excluded_but_recorded": 0, "would_pass_threshold_if_not_excluded": 0}
for (rid,) in c.execute("SELECT race_id FROM paper_tmq_decisions WHERE status='ok'").fetchall():
    t3, tq = c.execute("SELECT t3_board_at, q_board_at FROM paper_tmq_decisions WHERE race_id=?", (rid,)).fetchone()
    OT = dict(c.execute("SELECT combo,odds FROM odds_ts WHERE race_id=? AND bet_type='3t' AND fetched_at=?", (rid, t3)))
    OQ = dict(c.execute("SELECT combo,odds FROM odds_ts WHERE race_id=? AND bet_type='2f' AND fetched_at=?", (rid, tq)))
    rec = {k for (k,) in c.execute("SELECT combo FROM paper_tmq_bets WHERE race_id=?", (rid,))}
    sp = sum(1 / v for v in OT.values())
    for kq, oq in OQ.items():
        a, b = sorted(kq.split("-"), key=int); ab = f"{a}-{b}"
        ks = [k for k in OT if set(k.split("-")[:2]) == {a, b}]
        ep = sum(1 / OT[k] for k in ks); em = sum(1 / (OT[k] + 0.1) for k in ks)
        val = em / (em + sp - ep) * (oq - 0.1)
        cnt["pairs_checked"] += 1
        ex = []
        if oq < 3.0: ex.append("oq_lt3")
        if oq > 25.0: ex.append("oq_gt25")
        if max(1 / OT[k] for k in ks) > 0.5 * ep: ex.append("dominance")
        for e in ex: cnt[e] += 1
        if ex and ab in rec: cnt["excluded_but_recorded"] += 1
        if ex and val >= 1.08: cnt["would_pass_threshold_if_not_excluded"] += 1
out["T2_real_counts"] = cnt
print(json.dumps(out, ensure_ascii=False, indent=1))
