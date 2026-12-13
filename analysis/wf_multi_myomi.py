"""複数点・合成オッズで判定する「妙味」の検証。2026-12-10（saku の提案）。本番は変えない。

考え方: 1レースで複数の3連単を買う前提。買い目の集合 S について
  合成オッズ O_S = 1 / Σ(1/o_i)    （払戻均等に配分したとき、どれが当たっても戻る倍率）
  AI合計確率 P_S = Σ p_i
  集合の期待値 EV_S = P_S × O_S
EV_S と O_S が条件を満たすレースを「妙味あり」とする。

- 期間 2026-10-01〜12-09。条件選び（前半）10/01〜11/15、確認（後半）11/16〜12/09。
- AI確率: 12/10差し替え後の pre モデル（学習は8月まで）。判定は締切60秒前の3連単オッズ。
- 配分: 払戻均等（60秒前オッズで w_i ∝ 1/o_i）。払戻は確定配当で計算（オッズ変動の影響込み）。
  比較で均等配分も出す。100円単位の丸めは無視（1レース1単位として回収率を計算）。
- 買い目の選び方:
  prob: AI確率の高い順に、合計確率が cov に届くか maxn 点まで
  ev:   AI確率>=3% の目を 確率×オッズ の高い順に maxn 点
"""
import json, sys, itertools
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from collector.db import connect
from ml.trifecta import trifecta_probs
import lightgbm as lgb

W = ROOT / "analysis" / "wf"
CACHE = W / "multi_myomi_cache.npz"
def log(*a): print(datetime.now().strftime("%H:%M:%S"), *a, flush=True)

if CACHE.exists():
    z = np.load(CACHE, allow_pickle=True)
    RID, DATE, PR, OD, HIT, PAY = z["rid"], z["date"], z["pr"], z["od"], z["hit"], z["pay"]
else:
    te = pd.concat([pd.read_parquet(W / "pre_retrain" / f"feat_2026-{m}.parquet") for m in ("10", "11", "12")], ignore_index=True)
    feats = json.loads((ROOT / "ml/models/features_pre.json").read_text(encoding="utf-8"))["features"]
    for f in feats:
        if f not in te.columns: te[f] = np.nan
    model = lgb.Booster(model_file=str(ROOT / "ml/models/model_pre.txt"))
    te["raw"] = model.predict(te[feats].astype("float32"))
    te["p"] = te["raw"] / te.groupby("race_id")["raw"].transform("sum")
    conn = connect()
    rids = te.race_id.unique()
    pay = {r: (c, a) for r, c, a in conn.execute(f"SELECT race_id, combo, amount FROM payout WHERE bet_type='3t' AND race_id IN ({','.join(map(str, rids))})")}
    rd = dict(conn.execute(f"SELECT id, race_date FROM race WHERE id IN ({','.join(map(str, rids))})").fetchall())
    pos = te.groupby("race_id").indices; P = te["p"].to_numpy(); L = te["lane"].to_numpy()
    out = {k: [] for k in ("rid", "date", "pr", "od", "hit", "pay")}
    COMBOS = None
    for j, rid in enumerate(rids):
        r = conn.execute("SELECT race_date, close_at FROM race WHERE id=?", (int(rid),)).fetchone()
        if not r or not r[1] or rid not in pay or pay[rid][0] is None: continue
        lim = (datetime.strptime(f"{r[0]} {r[1]}", "%Y-%m-%d %H:%M") - timedelta(hours=9, seconds=60)).strftime("%Y-%m-%dT%H:%M:%S")
        t = conn.execute("SELECT MAX(fetched_at) FROM odds_ts WHERE race_id=? AND bet_type='3t' AND substr(fetched_at,1,19)<=?", (int(rid), lim)).fetchone()[0]
        if not t: continue
        b = {c: float(o) for c, o in conn.execute("SELECT combo, odds FROM odds_ts WHERE race_id=? AND bet_type='3t' AND fetched_at=? AND odds IS NOT NULL", (int(rid), t))}
        if len(b) < 100: continue
        idx = pos[rid]; p6 = P[idx][np.argsort(L[idx])]
        combos, tri = trifecta_probs(p6); COMBOS = combos
        out["rid"].append(int(rid)); out["date"].append(rd[rid]); out["pr"].append(tri.astype("float32"))
        out["od"].append(np.array([b.get(c, np.nan) for c in combos], dtype="float32"))
        out["hit"].append(combos.index(pay[rid][0]) if pay[rid][0] in combos else -1); out["pay"].append(pay[rid][1] or 0)
        if j % 2000 == 0: log("progress", j, len(rids))
    RID, DATE = np.array(out["rid"]), np.array(out["date"]); PR, OD = np.stack(out["pr"]), np.stack(out["od"])
    HIT, PAY = np.array(out["hit"]), np.array(out["pay"], dtype=float)
    np.savez(CACHE, rid=RID, date=DATE, pr=PR, od=OD, hit=HIT, pay=PAY)
log("races", len(RID))

ODn = np.where(np.isnan(OD), np.inf, OD)
ORD_P = np.argsort(-PR, axis=1)
EVi = np.where(PR >= 0.03, PR * np.where(np.isnan(OD), 0, OD), -1)
ORD_E = np.argsort(-EVi, axis=1)


def select(method, cov, maxn):
    """各レースの買い目インデックス集合（bool 行列 N×120）"""
    N = len(RID); S = np.zeros((N, 120), bool)
    if method == "prob":
        cp = np.cumsum(np.take_along_axis(PR, ORD_P, 1), 1)
        # cov に届くまで（届いた目を含む）、最大 maxn 点
        k = np.minimum((cp < cov).sum(1) + 1, maxn)
        for i in range(N): S[i, ORD_P[i, :k[i]]] = True
    else:
        for i in range(N):
            c = [x for x in ORD_E[i, :maxn] if EVi[i, x] > 0]
            S[i, c] = True
    return S & np.isfinite(ODn)


def run(S, evmin, omin, mask):
    inv = np.where(S, 1 / ODn, 0).sum(1)
    with np.errstate(divide="ignore"):
        O = np.where(inv > 0, 1 / inv, 0)
    Psum = np.where(S, PR, 0).sum(1); EV = Psum * O; n = S.sum(1)
    sel = mask & (n > 0) & (EV >= evmin) & (O >= omin)
    if sel.sum() == 0: return None
    hit = np.array([S[i, HIT[i]] if HIT[i] >= 0 else False for i in range(len(RID))])
    # 払戻均等: 1単位を w_i ∝ 1/o_i に配分。当たった目の重み × 確定配当/100
    w_hit = np.where(hit, (1 / ODn[np.arange(len(RID)), np.maximum(HIT, 0)]) / np.where(inv > 0, inv, 1), 0)
    ret_pay = w_hit * PAY / 100
    ret_eq = np.where(hit, PAY / 100 / np.maximum(n, 1), 0)
    r = ret_pay[sel]; pnl = r - 1; cum = np.cumsum(pnl)
    dd = float((np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]).max())
    return {"races": int(sel.sum()), "avg_points": round(float(n[sel].mean()), 2), "avg_synth_odds": round(float(O[sel].mean()), 2),
            "hit_rate": round(float(hit[sel].mean()), 4), "roi_payout_equal": round(float(r.mean()), 4),
            "roi_equal_stake": round(float(ret_eq[sel].mean()), 4), "max_dd_units": round(dd, 1),
            "ai_expected": round(float(EV[sel].mean()), 3)}


tune = DATE < "2026-11-16"; test = ~tune
res = []
for method, cov, maxn in itertools.chain(
        ((m, c, k) for m in ("prob",) for c in (0.3, 0.4, 0.5, 0.6) for k in (4, 6, 8, 10)),
        (("ev", 0, k) for k in (3, 4, 6, 8))):
    S = select(method, cov, maxn)
    for evmin in (0.9, 1.0, 1.1, 1.2, 1.3):
        for omin in (1.5, 2.0, 3.0, 5.0):
            a = run(S, evmin, omin, tune)
            if not a or a["races"] < 150: continue
            b = run(S, evmin, omin, test)
            res.append({"method": method, "cov": cov, "maxn": maxn, "ev_min": evmin, "synth_odds_min": omin, "tune": a, "test": b})
    log(method, cov, maxn, "done")
res.sort(key=lambda x: -x["tune"]["roi_payout_equal"])
allm = np.ones(len(RID), bool)
base = {"prob_cov40_max6_any": run(select("prob", 0.4, 6), 0, 0, allm),
        "prob_cov40_max6_O2": run(select("prob", 0.4, 6), 0, 2.0, allm)}
out = {"period": "tune 2026-10-01..11-15 / test 11-16..12-09", "races": int(len(RID)),
       "tune_races": int(tune.sum()), "test_races": int(test.sum()),
       "baseline_all_races": base, "top10_by_tune": res[:10], "n_configs": len(res),
       "test_roi_of_top10_mean": round(float(np.mean([r["test"]["roi_payout_equal"] for r in res[:10] if r["test"]])), 4)}
# 参考: 前半の上位10条件の後半成績が100%を超えた数
out["top10_test_over_100"] = sum(1 for r in res[:10] if r["test"] and r["test"]["roi_payout_equal"] > 1.0)
(W / "multi_myomi.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
log("DONE"); print(json.dumps(out, ensure_ascii=False, indent=1), flush=True)
