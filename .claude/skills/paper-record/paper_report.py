#!/usr/bin/env python3
"""paper 記録の読み取り専用レポート（/paper-record スキル用、2026-12-13）

- suimen.db を mode=ro で開く。settle（突合）はしない（run_paper.py --loop が行う）。
- paper / paper_f / paper_win（ルール別）: 件数・回収率・的中率・最大ドローダウン・レース単位ブートストラップ95%CI。
- 封印済み事前登録（TMQ-150 など）: 件数と進捗だけ。回収率は出さない（判定は規定件数到達時に1回だけ）。

使い方（WSL、リポジトリ直下）:
  ./.venv/bin/python3 -u .claude/skills/paper-record/paper_report.py [--since 2026-12-09] [--boot 2000]
"""
import argparse, os, sqlite3, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
CANDIDATES = [os.environ.get("SUIMEN_DB"), os.path.join(ROOT, "suimen.db"),
              "/mnt/c/Users/saqya/suimen-collector/suimen.db"]

# 途中で回収率を出さないテーブル（封印済み事前登録）: 表示名 -> (bets表, 目標件数)
SEALED = {"TMQ-150": ("paper_tmq_bets", 5000), "COMBO-Q8": ("combo_q8_snap", None)}
# 通常の paper: 表示名 -> (bets表, グループ列 or None)
OPEN = {"paper": ("paper_bets", None), "paper_f": ("paper_f_bets", None),
        "paper_win": ("paper_win_bets", "rule")}


def connect():
    for p in CANDIDATES:
        if p and os.path.exists(p):
            c = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=30)
            c.execute("PRAGMA busy_timeout=30000")
            return c, p
    sys.exit("suimen.db が見つかりません（SUIMEN_DB で指定可）")


def has_table(c, t):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone() is not None


def boot_ci(stake, pay, b, rng):
    n = len(stake)
    if n == 0:
        return None, None
    idx = rng.integers(0, n, size=(b, n), dtype=np.int32)
    s = stake[idx].sum(1); p = pay[idx].sum(1)
    r = np.where(s > 0, p / np.maximum(s, 1), np.nan)
    return float(np.nanpercentile(r, 2.5)), float(np.nanpercentile(r, 97.5))


def report_open(c, name, table, group, since, b, rng):
    if not has_table(c, table):
        print(f"{name}: テーブル無し"); return
    gsel = f"{group}," if group else "'-',"
    rows = c.execute(
        f"SELECT {gsel} race_id, min(decided_at), sum(stake), sum(coalesce(payout,0)), max(coalesce(hit,0)) "
        f"FROM {table} WHERE settled_at IS NOT NULL AND decided_at >= ? "
        f"GROUP BY {gsel} race_id ORDER BY 1, 3", (since,)).fetchall()
    pend = c.execute(f"SELECT count(*) FROM {table} WHERE settled_at IS NULL AND decided_at >= ?", (since,)).fetchone()[0]
    groups = {}
    for g, rid, dt, st, py, hit in rows:
        groups.setdefault(g, []).append((dt, st or 0, py or 0, hit))
    if not groups:
        print(f"{name}: 確定0件（未確定 {pend}）"); return
    for g, lst in groups.items():
        st = np.array([x[1] for x in lst], float); py = np.array([x[2] for x in lst], float)
        hits = sum(1 for x in lst if x[3])
        prof = np.cumsum(py - st); peak = np.maximum.accumulate(np.concatenate([[0], prof]))[1:]
        mdd = float((peak - prof).max()) if len(prof) else 0.0
        lo, hi = boot_ci(st, py, b, rng)
        roi = py.sum() / st.sum() if st.sum() else float("nan")
        label = name if group is None else f"{name}[{g}]"
        print(f"{label}: レース {len(lst)}  購入 {int(st.sum())}円  払戻 {int(py.sum())}円  "
              f"回収率 {roi:.1%}  95%CI [{lo:.1%}, {hi:.1%}]  的中R {hits}/{len(lst)}  最大DD {int(mdd)}円  未確定 {pend}")


def report_sealed(c, name, table, target, since):
    if not has_table(c, table):
        print(f"{name}: テーブル無し（未反映）"); return
    cols = [r[1] for r in c.execute(f"PRAGMA table_info({table})")]
    w = "WHERE decided_at >= ?" if "decided_at" in cols else ""
    n = c.execute(f"SELECT count(*) FROM {table} {w}", (since,) if w else ()).fetchone()[0]
    prog = f"／判定 {target} 点で1回（{n / target:.1%}）" if target else ""
    print(f"{name}: 記録 {n} 件{prog}。封印中のため回収率・的中率は出しません。")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="2000-01-01")
    ap.add_argument("--boot", type=int, default=2000)
    a = ap.parse_args()
    c, p = connect()
    rng = np.random.default_rng(0)
    print(f"DB: {p}（読み取り専用）  since={a.since}  bootstrap={a.boot}")
    for name, (t, g) in OPEN.items():
        report_open(c, name, t, g, a.since, a.boot, rng)
    for name, (t, target) in SEALED.items():
        report_sealed(c, name, t, target, a.since)


if __name__ == "__main__":
    main()
