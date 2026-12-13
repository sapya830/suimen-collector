"""的中率の較正 その3: 2パラメータのロジット再較正 logit(q)=a+b*logit(p) を 10月で学習→11-12月で帯別検証。
isotonic は端（高確率側）で件数が少なく過大になったため、滑らかな方式と比べる。全期間で学び直した a,b を calib_{stage}.json に保存。"""
import json, sys
from pathlib import Path
import numpy as np
import importlib.util
spec = importlib.util.spec_from_file_location("hc", Path(__file__).with_name("hit_calib_lib.py")); hc = importlib.util.module_from_spec(spec); spec.loader.exec_module(hc)
from sklearn.linear_model import LogisticRegression
ROOT = hc.ROOT; OUTM = ROOT / "ml/models_hitrate"
lg = lambda p: np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6)))
def fit(M, H):
    m = LogisticRegression(C=1e6, max_iter=200).fit(lg(M.ravel())[:, None], H.ravel())
    return float(m.intercept_[0]), float(m.coef_[0][0])
def apply(M, a, b): return 1 / (1 + np.exp(-(a + b * lg(M))))
res = {}
for stage in ("pre", "post"):
    rids, dates, M = hc.preds(stage); H, A = hc.hitmat(rids)
    tr = np.array([d < "2026-11-01" for d in dates]); te = ~tr
    a, b = fit(M[tr], H[tr]); C = apply(M[te], a, b)
    r = {"a": a, "b": b, "test_races": int(te.sum()), "calib_sum_mean": round(float(C.sum(1).mean()), 4)}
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
        r[f"top{K}_all"] = {"pred": round(float(pr.mean()), 4), "actual": round(float(h.mean()), 4)}
    res[stage] = r
    A2, B2 = fit(M, H)
    p = OUTM / f"calib_{stage}.json"; d = json.loads(p.read_text(encoding="utf-8"))
    d["logit"] = {"a": A2, "b": B2, "fit_period": "2026-10-01..2026-12-09", "wf_a": a, "wf_b": b}
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
(Path(__file__).with_name("result3.json")).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print("DONE", flush=True)
