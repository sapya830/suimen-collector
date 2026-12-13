"""的中率の較正 その4: 等件数ビン(各約1500点)の平均で isotonic → 線形補間（端の暴れを抑えた版）。
10月学習→11-12月で帯別検証。全期間で学び直した表を calib_{stage}.json の x,y に保存し method=interp とする。"""
import json
from pathlib import Path
import numpy as np
import importlib.util
spec = importlib.util.spec_from_file_location("hc", Path(__file__).with_name("hit_calib_lib.py")); hc = importlib.util.module_from_spec(spec); spec.loader.exec_module(hc)
from sklearn.isotonic import IsotonicRegression
ROOT = hc.ROOT; OUTM = ROOT / "ml/models_hitrate"
def fit(M, H, per=1500):
    x = M.ravel(); y = H.ravel().astype(float); o = np.argsort(x); x, y = x[o], y[o]
    nb = max(10, len(x) // per); edges = np.linspace(0, len(x), nb + 1).astype(int)
    bx = np.array([x[a:b].mean() for a, b in zip(edges[:-1], edges[1:])]); by = np.array([y[a:b].mean() for a, b in zip(edges[:-1], edges[1:])])
    w = np.diff(edges)
    yi = IsotonicRegression(y_min=0, y_max=1).fit(bx, by, sample_weight=w).predict(bx)
    # 右端の外挿: 最後のビンの比率で比例（ただし1以下）
    return bx, yi
def apply(M, bx, by):
    out = np.interp(M, bx, by)
    hi = M > bx[-1]; out[hi] = np.minimum(1, M[hi] * by[-1] / bx[-1])
    lo = M < bx[0]; out[lo] = M[lo] * by[0] / max(bx[0], 1e-9)
    return out
res = {}
for stage in ("pre", "post"):
    rids, dates, M = hc.preds(stage); H, A = hc.hitmat(rids)
    tr = np.array([d < "2026-11-01" for d in dates]); te = ~tr
    bx, by = fit(M[tr], H[tr]); C = apply(M[te], bx, by)
    r = {"test_races": int(te.sum()), "calib_sum_mean": round(float(C.sum(1).mean()), 4), "tail": [[round(float(a), 4), round(float(b), 4)] for a, b in zip(bx[-8:], by[-8:])]}
    order = np.argsort(-M[te], axis=1); Ht = H[te]; At = A[te]
    for K, edges in ((1, [.06, .08, .1, .12, .15, .2]), (3, [.15, .2, .25, .3, .35, .4]), (6, [.25, .3, .35, .4, .45, .5, .55]), (10, [.35, .4, .45, .5, .55, .6, .65])):
        idx = order[:, :K]; pr = np.take_along_axis(C, idx, 1).sum(1); h = np.take_along_axis(Ht, idx, 1).any(1)
        ret = np.take_along_axis(At, idx, 1).sum(1); bb = np.digitize(pr, edges); rows = []
        for j in range(len(edges) + 1):
            m = bb == j
            if m.sum() < 30: continue
            rows.append({"band": f"{(edges[j-1] if j else 0)*100:.0f}-{(edges[j] if j < len(edges) else 1)*100:.0f}%", "n": int(m.sum()),
                         "pred": round(float(pr[m].mean()), 3), "actual": round(float(h[m].mean()), 3), "roi": round(float(ret[m].sum() / (K * 100 * m.sum())), 3)})
        r[f"top{K}"] = rows
        r[f"top{K}_all"] = {"pred": round(float(pr.mean()), 4), "actual": round(float(h.mean()), 4), "roi": round(float(ret.sum() / (K * 100 * len(pr))), 4)}
        # 「推定的中率 t 以上」で絞った場合（累積）
        r[f"top{K}_thr"] = []
        for t in edges:
            m = pr >= t
            if m.sum() < 30: continue
            rr = ret[m] - K * 100; cum = np.cumsum(rr[np.argsort(dates[te][m], kind="stable")])
            r[f"top{K}_thr"].append({"thr": t, "races": int(m.sum()), "share": round(float(m.mean()), 3), "pred": round(float(pr[m].mean()), 3),
                                     "actual": round(float(h[m].mean()), 3), "roi": round(float(ret[m].sum() / (K * 100 * m.sum())), 3),
                                     "max_dd_yen": int((np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]).max())})
    res[stage] = r
    BX, BY = fit(M, H)
    p = OUTM / f"calib_{stage}.json"; d = json.loads(p.read_text(encoding="utf-8"))
    d.update({"method": "interp", "x": [round(float(v), 6) for v in BX], "y": [round(float(v), 6) for v in BY],
              "fit": "等件数ビン(約1500点)平均→isotonic→線形補間。範囲外は端ビンの比率で比例", "fit_period": "2026-10-01..2026-12-09", "races": int(len(rids))})
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
(Path(__file__).with_name("result4.json")).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print("DONE", flush=True)
