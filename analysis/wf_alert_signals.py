"""注目通知(ml/alerts.py)の3信号を、締切60秒前オッズで後から再現して実績を測る。2026-12-10
本番の通知条件は変えない（集計と条件案の提示のみ）。

- 期間: 2026-10-01〜12-09（新 pre モデルの学習外。モデルは ml/models/model_pre.txt＝12/10差し替え後）
- 特徴量: analysis/wf/pre_retrain/feat_2026-1[0-2].parquet（wf_retrain.py pre が作成）
- 1) 妙味/乖離: AI確率>=ev_min_prob の目のうち EV(確率×60秒前オッズ)最大の1点。EV>=ev_min で発火 → その1点を100円
- 2) 大荒れ予感: 本命不在（最大1着確率<=0.30、または風3m以上かつ<=0.5）→ 3連単配当の分布を比較（買い目なし）
- 3) 本命妙味: 最大1着確率>=0.60 かつ AI本線(確率最大の3連単)の確率×オッズ>=1.5 → 本線1点を100円
- 比較用に 妙味の ev_min / ev_min_prob を格子で振る。払戻は確定配当（オッズは60秒前で判定）。
"""
import json, sys
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from collector.db import connect
from ml.trifecta import trifecta_probs
import lightgbm as lgb

W = ROOT / "analysis" / "wf"
def log(*a): print(datetime.now().strftime("%H:%M:%S"), *a, flush=True)

te = pd.concat([pd.read_parquet(W / "pre_retrain" / f"feat_2026-{m}.parquet") for m in ("10", "11", "12")], ignore_index=True)
feats = json.loads((ROOT / "ml/models/features_pre.json").read_text(encoding="utf-8"))["features"]
for f in feats:
    if f not in te.columns: te[f] = np.nan
model = lgb.Booster(model_file=str(ROOT / "ml/models/model_pre.txt"))
te["raw"] = model.predict(te[feats].astype("float32"))
te["p"] = te["raw"] / te.groupby("race_id")["raw"].transform("sum")
log("races", te.race_id.nunique())

conn = connect()
def board60(rid):
    r = conn.execute("SELECT race_date, close_at FROM race WHERE id=?", (rid,)).fetchone()
    if not r or not r[1]: return None
    lim = (datetime.strptime(f"{r[0]} {r[1]}", "%Y-%m-%d %H:%M") - timedelta(hours=9, seconds=60)).strftime("%Y-%m-%dT%H:%M:%S")
    t = conn.execute("SELECT MAX(fetched_at) FROM odds_ts WHERE race_id=? AND bet_type='3t' AND substr(fetched_at,1,19)<=?", (rid, lim)).fetchone()[0]
    if not t: return None
    return {c: float(o) for c, o in conn.execute("SELECT combo, odds FROM odds_ts WHERE race_id=? AND bet_type='3t' AND fetched_at=? AND odds IS NOT NULL", (rid, t))}

rids = te.race_id.unique()
pay = {r: (c, a) for r, c, a in conn.execute(f"SELECT race_id, combo, amount FROM payout WHERE bet_type='3t' AND race_id IN ({','.join(map(str, rids))})")}
wind = dict(conn.execute(f"SELECT race_id, wind_speed_m FROM before_info WHERE race_id IN ({','.join(map(str, rids))})").fetchall())
pos = te.groupby("race_id").indices; P = te["p"].to_numpy(); L = te["lane"].to_numpy()
rows = []
for j, rid in enumerate(rids):
    b = board60(int(rid))
    if not b or len(b) < 100: continue
    idx = pos[rid]; p6 = P[idx][np.argsort(L[idx])]
    combos, tri = trifecta_probs(p6)
    pc, ac = pay.get(rid, (None, None))
    if pc is None: continue
    od = np.array([b.get(c, np.nan) for c in combos]); ev = tri * od
    ti = int(np.argmax(tri))
    rows.append({"race_id": int(rid), "max_win": float(p6.max()), "wind": wind.get(rid),
                 "top_combo": combos[ti], "top_p": float(tri[ti]), "top_odds": float(od[ti]) if not np.isnan(od[ti]) else None,
                 "res": pc, "pay": ac or 0,
                 "cand": [(combos[k], float(tri[k]), float(od[k])) for k in range(120) if not np.isnan(od[k]) and tri[k] >= 0.03]})
    if j % 2000 == 0: log("progress", j, len(rids))
log("with board", len(rows))

def evaluate(bets):
    """bets: list of (race_id, combo_hit_bool, payout). 各100円"""
    if not bets: return {"n": 0}
    pnl = np.array([(pay_ if hit else 0) - 100 for _, hit, pay_ in bets])
    cum = np.cumsum(pnl); dd = (np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]).max()
    hits = sum(1 for _, h, _ in bets if h)
    return {"n": len(bets), "hits": hits, "hit_rate": round(hits / len(bets), 4),
            "roi": round(1 + pnl.sum() / (100 * len(bets)), 4), "max_dd": int(dd)}

out = {"period": "2026-10-01..2026-12-09", "races": len(rows), "myomi_grid": [], "notes": "60秒前オッズで判定、払戻は確定配当"}
# 1) 妙味グリッド
for evmin in (1.2, 1.5, 2.0, 3.0, 4.0):
    for pmin in (0.03, 0.05, 0.08, 0.12):
        bets = []
        for r in rows:
            c = [x for x in r["cand"] if x[1] >= pmin]
            if not c: continue
            cb, pr, o = max(c, key=lambda x: x[1] * x[2])
            if pr * o >= evmin: bets.append((r["race_id"], cb == r["res"], r["pay"]))
        e = evaluate(bets); e.update({"ev_min": evmin, "ev_min_prob": pmin}); out["myomi_grid"].append(e)
out["myomi_current"] = next(g for g in out["myomi_grid"] if g["ev_min"] == 3.0 and g["ev_min_prob"] == 0.08)
# 3) 本命妙味
bets = [(r["race_id"], r["top_combo"] == r["res"], r["pay"]) for r in rows
        if r["max_win"] >= 0.60 and r["top_odds"] and r["top_p"] * r["top_odds"] >= 1.5]
out["honmei_current"] = evaluate(bets)
for pmin, evm in ((0.5, 1.2), (0.6, 1.2), (0.7, 1.5), (0.7, 2.0)):
    bets = [(r["race_id"], r["top_combo"] == r["res"], r["pay"]) for r in rows
            if r["max_win"] >= pmin and r["top_odds"] and r["top_p"] * r["top_odds"] >= evm]
    e = evaluate(bets); e.update({"p1_min": pmin, "ev_min": evm}); out.setdefault("honmei_grid", []).append(e)
# 2) 大荒れ
ar = [r for r in rows if r["max_win"] <= 0.30 or (r["wind"] is not None and r["wind"] >= 3 and r["max_win"] <= 0.5)]
allp = np.array([r["pay"] for r in rows]); arp = np.array([r["pay"] for r in ar]) if ar else np.array([0])
out["arashi"] = {"n": len(ar), "share": round(len(ar) / len(rows), 4),
                 "median_pay_flag": int(np.median(arp)), "median_pay_all": int(np.median(allp)),
                 "pay_ge_10000_flag": round(float((arp >= 10000).mean()), 4), "pay_ge_10000_all": round(float((allp >= 10000).mean()), 4)}
(W / "alert_signals.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
log("DONE", json.dumps({k: v for k, v in out.items() if k != "myomi_grid"}, ensure_ascii=False))
for g in out["myomi_grid"]: print(g, flush=True)
