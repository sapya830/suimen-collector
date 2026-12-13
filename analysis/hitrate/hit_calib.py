"""的中率表示の較正チェック（2026-12-11、表示専用・読み取りのみ）。
現行の表示モデル ml/models (pre/post, 学習〜2026-08, 較正2026-09) を
2026-10-01〜12-09 の検証期間（学習に未使用）に当て、3連単の「推定的中率」が実際と合うかを見る。
比較: 60秒前オッズ逆算確率(市場)。WF較正: 10月で isotonic → 11-12月で検証。
出力: analysis/hitrate/result.json, calib.csv
"""
import json, sqlite3, sys, time
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ml.predict import load_model
from ml.trifecta import trifecta_matrix, COMBOS
from sklearn.isotonic import IsotonicRegression
OUT = ROOT / "analysis/hitrate"; T0 = time.time()
def log(*a): print(f"[{time.time()-T0:5.0f}s]", *a, flush=True)
cidx = {c: i for i, c in enumerate(COMBOS)}
conn = sqlite3.connect(f"file:{ROOT}/suimen.db?mode=ro", uri=True, timeout=60)
pay = pd.read_sql_query("select race_id, combo, amount from payout where bet_type='3t' and race_id in (select id from race where race_date>='2026-10-01')", conn).dropna()
win = {}
amt = {}
for r in pay.itertuples():
    if r.combo in cidx: win.setdefault(r.race_id, set()).add(cidx[r.combo]); amt.setdefault(r.race_id, {})[cidx[r.combo]] = r.amount
bz = np.load(ROOT / "analysis/wf/boards.npz", allow_pickle=True)
_O, _R = bz["O60"], bz["rid"]
keep_o = np.array([d >= "2026-10-01" for d in bz["dates"]])
o60 = {int(r): o for r, o in zip(_R[keep_o], _O[keep_o])}
del _O

def preds(stage):
    fs = [ROOT / f"analysis/wf/{stage}_retrain/feat_{m}.parquet" for m in ("2026-10", "2026-11", "2026-12")]
    df = pd.concat([pd.read_parquet(f) for f in fs if f.exists()], ignore_index=True)
    model, iso, feats = load_model(stage, str(ROOT / "ml/models"))
    for f in feats:
        if f not in df.columns: df[f] = np.nan
    X = df[feats].apply(pd.to_numeric, errors="coerce")
    df["p"] = np.clip(iso.predict(model.predict(X)), 1e-6, None)
    df = df[df.groupby("race_id").lane.transform("count") == 6]
    df["p"] = df.p / df.groupby("race_id").p.transform("sum")
    pv = df.pivot(index="race_id", columns="lane", values="p")
    dates = df.drop_duplicates("race_id").set_index("race_id").race_date.reindex(pv.index)
    keep = [r for r in pv.index if r in win]
    return np.array(keep), dates.reindex(keep).astype(str).to_numpy(), trifecta_matrix(pv.loc[keep].to_numpy())

def hitmat(rids):
    H = np.zeros((len(rids), 120), bool); A = np.zeros((len(rids), 120))
    for i, r in enumerate(rids):
        for k in win[r]: H[i, k] = True; A[i, k] = amt[r][k]
    return H, A

def topk_stats(M, H, A, O, mask, Ks=(1, 2, 3, 4, 6, 8, 10, 15, 20)):
    order = np.argsort(-M, axis=1); out = []
    for K in Ks:
        idx = order[:, :K]; pr = np.take_along_axis(M, idx, 1).sum(1)[mask]
        h = np.take_along_axis(H, idx, 1).any(1)[mask]
        ret = np.take_along_axis(A, idx, 1).sum(1)[mask]
        ok = ~np.isnan(np.take_along_axis(O, idx, 1)).any(1)[mask]
        q = np.where(np.isnan(O), 0, 1 / np.where(np.isnan(O), 1, O)); q = q / np.maximum(q.sum(1, keepdims=True), 1e-9)
        qm = np.take_along_axis(q, idx, 1).sum(1)[mask]
        out.append({"K": K, "n": int(mask.sum()), "pred": round(float(pr.mean()), 4), "actual": round(float(h.mean()), 4),
                    "mkt_prob_of_same_set": round(float(qm[ok].mean()), 4) if ok.any() else None,
                    "roi": round(float(ret.sum() / (K * 100 * mask.sum())), 4)})
    return out

def bins(pred, hit, edges):
    b = np.digitize(pred, edges); rows = []
    for j in range(len(edges) + 1):
        m = b == j
        if m.sum() < 30: continue
        rows.append({"lo": float(edges[j-1]) if j else 0.0, "hi": float(edges[j]) if j < len(edges) else 1.0,
                     "n": int(m.sum()), "pred": round(float(pred[m].mean()), 4), "actual": round(float(hit[m].mean()), 4)})
    return rows

def cover_sets(M, H, A, O, mask, cov, maxn):
    order = np.argsort(-M, axis=1); Ms = np.take_along_axis(M, order, 1)
    cum = np.cumsum(Ms, 1); excl = np.c_[np.zeros(len(M)), cum[:, :-1]]
    take = (excl < cov) & (np.arange(120)[None] < maxn)
    pr = (Ms * take).sum(1); h = (np.take_along_axis(H, order, 1) & take).any(1)
    ret = (np.take_along_axis(A, order, 1) * take).sum(1); n = take.sum(1)
    return pr, h, ret, n

res = {"period": "2026-10-01..2026-12-09（表示モデルの学習・較正に未使用）"}
for stage in ("pre", "post"):
    rids, dates, M = preds(stage); log(stage, "races", len(rids))
    H, A = hitmat(rids); O = np.stack([o60.get(int(r), np.full(120, np.nan)) for r in rids])
    allm = np.ones(len(rids), bool); hasO = ~np.isnan(O).all(1)
    r = {"n_races": int(len(rids)), "topK_all": topk_stats(M, H, A, O, allm), "topK_with_odds60": topk_stats(M, H, A, O, hasO)}
    # 1点ごとの較正（全120組）
    r["combo_calib"] = bins(M.ravel(), H.ravel(), np.array([.005, .01, .02, .03, .05, .08, .12, .18, .25, .35]))
    # 市場（60秒前オッズ逆算）の1点較正
    q = np.where(np.isnan(O), 0, 1 / np.where(np.isnan(O), 1, O)); q = q / np.maximum(q.sum(1, keepdims=True), 1e-9)
    r["market_combo_calib"] = bins(q[hasO].ravel(), H[hasO].ravel(), np.array([.005, .01, .02, .03, .05, .08, .12, .18, .25, .35]))
    # 「合計○%まで・最大○点」セット（画面の『おすすめ』と同じ作り）の予測vs実際、推定的中率の帯別
    r["cover_sets"] = []
    for cov, maxn in [(0.2, 6), (0.3, 6), (0.4, 6), (0.5, 10), (0.6, 20)]:
        pr, h, ret, n = cover_sets(M, H, A, O, allm, cov, maxn)
        r["cover_sets"].append({"cov": cov, "maxn": maxn, "n": int(len(pr)), "avg_points": round(float(n.mean()), 2),
                                "pred": round(float(pr.mean()), 4), "actual": round(float(h.mean()), 4), "roi": round(float(ret.sum() / (n.sum() * 100)), 4)})
    # レースの絞り込み: 上位6点の推定的中率の帯ごと（ユーザーが「○%以上」で絞る想定）
    order = np.argsort(-M, axis=1)
    for K in (1, 3, 6, 10):
        idx = order[:, :K]; pr = np.take_along_axis(M, idx, 1).sum(1); h = np.take_along_axis(H, idx, 1).any(1)
        ret = np.take_along_axis(A, idx, 1).sum(1)
        edges = {1: [.1, .15, .2, .25, .3, .4], 3: [.2, .3, .4, .5, .6], 6: [.3, .4, .5, .6, .7, .8], 10: [.4, .5, .6, .7, .8, .9]}[K]
        bb = bins(pr, h, np.array(edges)); bidx = np.digitize(pr, edges)
        for row, j in zip(bb, [j for j in range(len(edges) + 1) if (bidx == j).sum() >= 30]):
            m = bidx == j; row["roi"] = round(float(ret[m].sum() / (K * 100 * m.sum())), 4)
        r[f"race_filter_top{K}"] = bb
        # 閾値以上で絞った場合（累積）
        r[f"threshold_top{K}"] = []
        for t in edges:
            m = pr >= t
            if m.sum() < 30: continue
            rr = (ret[m] - K * 100); cum = np.cumsum(rr[np.argsort(dates[m], kind="stable")])
            mdd = float((np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]).max())
            r[f"threshold_top{K}"].append({"thr": t, "races": int(m.sum()), "share": round(float(m.mean()), 3), "pred": round(float(pr[m].mean()), 4),
                                           "actual": round(float(h[m].mean()), 4), "roi": round(float(ret[m].sum() / (K * 100 * m.sum())), 4), "max_dd_yen": int(mdd)})
    # WF 較正: 10月で isotonic（1点確率→的中）を学習し、11-12月で検証
    tr = np.array([d < "2026-11-01" for d in dates]); te = ~tr
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(M[tr].ravel(), H[tr].ravel())
    Mc = iso.predict(M[te].ravel()).reshape(M[te].shape)
    r["wf_iso_test_topK"] = {"raw": topk_stats(M[te], H[te], A[te], O[te], np.ones(te.sum(), bool)),
                             "iso": topk_stats(Mc, H[te], A[te], O[te], np.ones(te.sum(), bool))}
    r["wf_iso_points"] = [[round(float(x), 4), round(float(y), 4)] for x, y in zip(iso.X_thresholds_[::max(1, len(iso.X_thresholds_)//40)], iso.y_thresholds_[::max(1, len(iso.X_thresholds_)//40)])]
    res[stage] = r
(OUT / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
log("DONE")
