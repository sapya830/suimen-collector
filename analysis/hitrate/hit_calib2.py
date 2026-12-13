"""的中率の較正 その2: 10月で学習した isotonic を11-12月で帯別に検証し、
最後に全期間(10/1〜12/9)で学び直した較正表を ml/models_hitrate/calib_{pre,post}.json に出す（表示専用）。"""
import json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import importlib.util
spec = importlib.util.spec_from_file_location("hc", Path(__file__).with_name("hit_calib_lib.py")); hc = importlib.util.module_from_spec(spec); spec.loader.exec_module(hc)
from sklearn.isotonic import IsotonicRegression
ROOT = hc.ROOT; OUTM = ROOT / "ml/models_hitrate"; OUTM.mkdir(exist_ok=True)
res = {}
for stage in ("pre", "post"):
    rids, dates, M = hc.preds(stage); H, A = hc.hitmat(rids)
    tr = np.array([d < "2026-11-01" for d in dates]); te = ~tr
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(M[tr].ravel(), H[tr].ravel())
    C = iso.predict(M[te].ravel()).reshape(M[te].shape)
    Cn = C / C.sum(1, keepdims=True)
    r = {"test_races": int(te.sum()), "calib_sum_mean": round(float(C.sum(1).mean()), 4)}
    order = np.argsort(-M[te], axis=1); Ht = H[te]; At = A[te]
    for name, X in (("iso", C), ("iso_norm", Cn)):
        for K, edges in ((1, [.06, .08, .1, .12, .15, .2]), (3, [.15, .2, .25, .3, .35, .4]), (6, [.25, .3, .35, .4, .45, .5, .55]), (10, [.35, .4, .45, .5, .55, .6, .65])):
            idx = order[:, :K]; pr = np.take_along_axis(X, idx, 1).sum(1); h = np.take_along_axis(Ht, idx, 1).any(1)
            ret = np.take_along_axis(At, idx, 1).sum(1)
            b = np.digitize(pr, edges); rows = []
            for j in range(len(edges) + 1):
                m = b == j
                if m.sum() < 30: continue
                rows.append({"band": f"{(edges[j-1] if j else 0)*100:.0f}-{(edges[j] if j < len(edges) else 1)*100:.0f}%", "n": int(m.sum()),
                             "pred": round(float(pr[m].mean()), 3), "actual": round(float(h[m].mean()), 3), "roi": round(float(ret[m].sum() / (K * 100 * m.sum())), 3)})
            r[f"{name}_top{K}"] = rows
    res[stage] = r
    # 本番表示用: 全期間で学び直し
    full = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(M.ravel(), H.ravel())
    (OUTM / f"calib_{stage}.json").write_text(json.dumps({
        "x": [round(float(v), 6) for v in full.X_thresholds_], "y": [round(float(v), 6) for v in full.y_thresholds_],
        "fit_period": "2026-10-01..2026-12-09", "races": int(len(rids)), "base_model": f"ml/models/model_{stage}.txt",
        "note": "3連単1点のAI確率(Plackett-Luce)→実際の的中率。np.interp で適用。表示専用"}, ensure_ascii=False), encoding="utf-8")
(Path(__file__).with_name("result2.json")).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print("DONE", flush=True)
