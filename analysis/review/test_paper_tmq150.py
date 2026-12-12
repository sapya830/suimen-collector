"""TMQ-150 paper 記録のテスト。本番DBは読み取りのみ（ATTACH mode=ro / コピー元として読むだけ）。記録は一時DB。
  ./.venv/bin/python3 -u analysis/review/test_paper_tmq150.py <worktree> <tmpdir>
"""
import sys, os, sqlite3, json, shutil
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

WT, TMP = sys.argv[1], sys.argv[2]
sys.path.insert(0, WT)
from ml import paper_tmq150 as pq

PROD = "file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro"
os.makedirs(TMP, exist_ok=True)
res = {}

# ---- T1: 実データ（12/11・12/12 の締切済みレース）。一時DBに本番を読み取り専用で ATTACH ----
t1 = os.path.join(TMP, "t1.db")
if os.path.exists(t1): os.remove(t1)
c = sqlite3.connect(t1, timeout=60); c.execute("PRAGMA busy_timeout=60000")
c.execute(f"ATTACH DATABASE '{PROD}' AS prod")
now = datetime.now(timezone.utc)
st = Counter(); notes = Counter(); gaps = []
for d in ("2026-12-11", "2026-12-12"):
    for rid, ca in c.execute("SELECT id, close_at FROM prod.race WHERE race_date=? AND close_at IS NOT NULL", (d,)).fetchall():
        cu = (datetime.strptime(f"{d} {ca}", "%Y-%m-%d %H:%M") - timedelta(hours=9)).replace(tzinfo=timezone.utc)
        if cu > now: continue
        r = pq.record(c, rid)
        st[(d, r["status"])] += 1
        if r["status"] != "ok": notes[(d, r.get("note", "")[:14])] += 1
        if r.get("gap_sec") is not None: gaps.append(round(r["gap_sec"]))
res["T1_real"] = {"status": {f"{k[0]} {k[1]}": v for k, v in st.items()},
                  "skip_reasons": {f"{k[0]} {k[1]}": v for k, v in notes.items()}, "gaps_sec": sorted(gaps),
                  "tables_in_prod_untouched": c.execute("SELECT count(*) FROM prod.sqlite_master WHERE name LIKE 'paper_tmq%'").fetchone()[0] == 0}
c.close()

# ---- T2: 仕組みの確認（合成）。12/11 の行を一時DBへコピーし、確定2連複板の時刻を締切200秒前に付け替える ----
# 2連複が確定オッズなので回収率は後知恵。回収率は出さず、計算・除外・精算の正しさだけを見る。
t2 = os.path.join(TMP, "t2.db")
if os.path.exists(t2): os.remove(t2)
p = sqlite3.connect(PROD, uri=True, timeout=60); p.execute("PRAGMA busy_timeout=60000")
s = sqlite3.connect(t2)
for t in ("race", "program_entry", "odds_ts", "payout", "result"):
    s.execute(p.execute("SELECT sql FROM sqlite_master WHERE name=?", (t,)).fetchone()[0])
rids = [r[0] for r in p.execute("SELECT id FROM race WHERE race_date='2026-12-11' AND close_at IS NOT NULL")]
q = ",".join("?" * len(rids))
for t, col in (("race", "id"), ("program_entry", "race_id"), ("payout", "race_id"), ("result", "race_id")):
    rows = p.execute(f"SELECT * FROM {t} WHERE {col} IN ({q})", rids).fetchall()
    s.executemany(f"INSERT INTO {t} VALUES ({','.join('?' * len(rows[0]))})", rows)
rows = p.execute(f"SELECT * FROM odds_ts WHERE race_id IN ({q}) AND bet_type IN ('3t','2f')", rids).fetchall()
s.executemany("INSERT INTO odds_ts VALUES (?,?,?,?,?,?)", rows)
s.commit(); p.close()
close = {rid: (datetime.strptime(f"{d} {ca}", "%Y-%m-%d %H:%M") - timedelta(hours=9)).replace(tzinfo=timezone.utc)
         for rid, d, ca in s.execute("SELECT id, race_date, close_at FROM race")}
for rid in rids:
    t = s.execute("SELECT max(fetched_at) FROM odds_ts WHERE race_id=? AND bet_type='2f'", (rid,)).fetchone()[0]
    if t:
        s.execute("UPDATE odds_ts SET fetched_at=? WHERE race_id=? AND bet_type='2f' AND fetched_at=?",
                  ((close[rid] - timedelta(seconds=200)).isoformat(), rid, t))
s.commit()
st = Counter(); nb = 0; manual_max_err = 0.0; checked = 0
for rid in rids:
    r = pq.record(s, rid); st[r["status"]] += 1; nb += len(r["bets"])
    if r["status"] == "ok":
        # 独立に p_- を再計算して照合（全15組、閾値に関係なく）
        t3, tq = r["t3_board_at"], r["q_board_at"]
        OT = {k: v for k, v in s.execute("SELECT combo,odds FROM odds_ts WHERE race_id=? AND bet_type='3t' AND fetched_at=?", (rid, t3))}
        OQ = {k: v for k, v in s.execute("SELECT combo,odds FROM odds_ts WHERE race_id=? AND bet_type='2f' AND fetched_at=?", (rid, tq))}
        for kq, oq in OQ.items():
            a, b = sorted(kq.split("-"))
            ins = [k for k in OT if set(k.split("-")[:2]) == {a, b}]
            assert len(ins) == 8
            num = sum(1 / (OT[k] + 0.1) for k in ins); den = num + sum(1 / OT[k] for k in OT if k not in ins)
            pm = num / den
            sel = 3.0 <= oq <= 25.0 and max(1 / OT[k] for k in ins) <= 0.5 * sum(1 / OT[k] for k in ins) and pm * (oq - 0.1) >= 1.08
            got = [x for x in r["bets"] if x["combo"] == f"{a}-{b}"]
            assert sel == bool(got), (rid, kq, sel, got)
            if got: manual_max_err = max(manual_max_err, abs(got[0]["p_minus"] - pm)); checked += 1
n_set = pq.settle(s)
chk = s.execute("""SELECT count(*), sum(b.hit=1), sum(CASE WHEN b.hit=1 THEN b.payout=p.amount ELSE 1 END), sum(b.hit=-1)
                   FROM paper_tmq_bets b JOIN payout p ON p.race_id=b.race_id AND p.bet_type='2f'""").fetchone()
hit_ok = s.execute("""SELECT count(*) FROM paper_tmq_bets b JOIN payout p ON p.race_id=b.race_id AND p.bet_type='2f'
                      WHERE (b.hit=1) != (b.combo = (CASE WHEN CAST(substr(p.combo,1,1) AS INT) < CAST(substr(p.combo,3,1) AS INT)
                                                     THEN p.combo ELSE substr(p.combo,3,1)||'-'||substr(p.combo,1,1) END)) AND b.hit != -1""").fetchone()[0]
res["T2_synthetic"] = {"status": dict(st), "bets": nb, "p_minus_checked": checked, "p_minus_max_abs_err": manual_max_err,
                       "settled": n_set, "hits": chk[1], "hit_payout_equals_official": chk[2] == chk[0], "refunds": chk[3],
                       "hit_flag_mismatch": hit_ok}

# ---- T3: 除外・返還の個別ケース（T2 の一時DBのコピーを壊して確認） ----
okr = [r[0] for r in s.execute("SELECT race_id FROM paper_tmq_decisions WHERE status='ok'")]
betr = [r[0] for r in s.execute("SELECT DISTINCT race_id FROM paper_tmq_bets")]
s.close()
cases = {}
def fresh(name):
    f = os.path.join(TMP, f"t3_{name}.db"); shutil.copy(t2, f)
    x = sqlite3.connect(f); x.execute("DELETE FROM paper_tmq_decisions"); x.execute("DELETE FROM paper_tmq_bets"); x.commit(); return x
rid = okr[0]
x = fresh("q14"); tq = x.execute("SELECT max(fetched_at) FROM odds_ts WHERE race_id=? AND bet_type='2f'", (rid,)).fetchone()[0]
x.execute("DELETE FROM odds_ts WHERE id=(SELECT min(id) FROM odds_ts WHERE race_id=? AND bet_type='2f' AND fetched_at=?)", (rid, tq)); x.commit()
cases["2連複1点欠け"] = pq.record(x, rid)["note"]
x = fresh("t3none"); t3u = pq.evaluate_race(x, rid)["t3_board_at"]
x.execute("UPDATE odds_ts SET odds=NULL WHERE id=(SELECT max(id) FROM odds_ts WHERE race_id=? AND bet_type='3t' AND fetched_at=?)", (rid, t3u)); x.commit()
r = pq.evaluate_race(x, rid); cases["3連単に欠場相当のNULL"] = f"{r['status']} {r.get('note')}"
x = fresh("boat5"); x.execute("DELETE FROM program_entry WHERE race_id=? AND lane=6", (rid,)); x.commit()
cases["出走5艇"] = pq.evaluate_race(x, rid)["note"]
x = fresh("gap"); x.execute("UPDATE odds_ts SET fetched_at=? WHERE race_id=? AND bet_type='2f' AND fetched_at<?",
                            ((close[rid] - timedelta(seconds=268)).isoformat(), rid, close[rid].isoformat())); x.commit()
cases["2連複268秒前（窓内・時刻差超え）"] = pq.evaluate_race(x, rid).get("note")
x = fresh("market"); x.execute("UPDATE odds_ts SET odds=odds*0.9 WHERE race_id=? AND bet_type='3t'", (rid,)); x.commit()
cases["3連単オッズ×0.9（控除不整合）"] = pq.evaluate_race(x, rid).get("note")[:20]
rb = betr[0]
x = fresh("refund"); pq.record(x, rb); combo = x.execute("SELECT combo FROM paper_tmq_bets WHERE race_id=?", (rb,)).fetchone()[0]
x.execute("UPDATE result SET rank='欠' WHERE race_id=? AND lane=?", (rb, int(combo.split('-')[0]))); x.commit(); pq.settle(x)
cases["買い目の艇が欠場→返還"] = x.execute("SELECT hit, payout FROM paper_tmq_bets WHERE race_id=? AND combo=?", (rb, combo)).fetchone()
x = fresh("fuseiritsu"); pq.record(x, rb); x.execute("UPDATE payout SET combo=NULL, amount=NULL WHERE race_id=? AND bet_type='2f'", (rb,)); x.commit(); pq.settle(x)
cases["不成立→返還"] = x.execute("SELECT DISTINCT hit, payout FROM paper_tmq_bets WHERE race_id=?", (rb,)).fetchall()
x = fresh("err"); x.execute("DROP TABLE program_entry"); x.commit()
r = pq.record(x, rid); cases["表が無い→error記録して続行"] = (r["status"], x.execute("SELECT status FROM paper_tmq_decisions WHERE race_id=?", (rid,)).fetchone())
res["T3_cases"] = cases
res["summary_shape"] = pq.summary(sqlite3.connect(t2))
print(json.dumps(res, ensure_ascii=False, indent=1, default=str))
