"""AIの2連対・3連対確率の補正（表示専用）。2026-12-14、読み取りのみ。

AIの1着確率から Plackett-Luce で出す2連対・3連対確率は、上位艇で高すぎ・下位艇で低すぎる
（11/1〜12/9 で ◎の2連対 予測83%→実際76%、ai_display_check.json）。
1着確率と同じく学習・補正に使っていない期間で、ウォークフォワードで補正を作って確かめる:
  学習 2026-11-01〜11-25 で isotonic（予測→実際）、検証 2026-11-26〜12-09 で印ごとに 予測(生)・予測(補正後)・実際 を比べる。
  その後、表示用の補正表は 11-01〜12-09 全体で作り直す（検証で使った手順と同じ）。
出力: analysis/ui_stage3/place_calib.json、ml/models_hitrate/place_{pre,post}.json（表示用の補正表）
"""
import json, sqlite3, sys
from pathlib import Path
import numpy as np, pandas as pd
DATA = Path("/mnt/c/Users/saqya/suimen-collector"); sys.path.insert(0, str(DATA))
W = Path(__file__).resolve().parents[2]
from ml.predict import load_model
from ml.trifecta import trifecta_matrix, COMBOS
from sklearn.isotonic import IsotonicRegression
START, CUT, END = "2026-11-01", "2026-11-25", "2026-12-09"
conn = sqlite3.connect(f"file:{DATA}/suimen.db?mode=ro", uri=True, timeout=60)
res = pd.read_sql_query(f"select race_id, lane, rank from result where race_id in (select id from race where race_date between '{START}' and '{END}')", conn)
res["rk"] = pd.to_numeric(res["rank"], errors="coerce")
rk = {(r.race_id, r.lane): r.rk for r in res.itertuples()}

def preds(stage):
    fs = [DATA / f"analysis/wf/{stage}_retrain/feat_{m}.parquet" for m in ("2026-11", "2026-12")]
    df = pd.concat([pd.read_parquet(f) for f in fs if f.exists()], ignore_index=True)
    df["race_date"] = df.race_date.astype(str)
    df = df[(df.race_date >= START) & (df.race_date <= END)]
    model, iso, feats = load_model(stage, str(DATA / "ml/models"))
    for f in feats:
        if f not in df.columns: df[f] = np.nan
    df["p"] = np.clip(iso.predict(model.predict(df[feats].apply(pd.to_numeric, errors="coerce"))), 1e-6, None)
    df = df[df.groupby("race_id").lane.transform("count") == 6]
    df["p"] = df.p / df.groupby("race_id").p.transform("sum")
    pv = df.pivot(index="race_id", columns="lane", values="p")
    dates = df.drop_duplicates("race_id").set_index("race_id").race_date.reindex(pv.index).to_numpy()
    return pv.index.to_numpy(), dates, pv.to_numpy()

def place(P):
    tri = trifecta_matrix(P); t2 = np.zeros_like(P); t3 = np.zeros_like(P)
    for k, c in enumerate(COMBOS):
        a, b, cc = (int(x) - 1 for x in c.split("-"))
        t2[:, a] += tri[:, k]; t2[:, b] += tri[:, k]; t3[:, a] += tri[:, k]; t3[:, b] += tri[:, k]; t3[:, cc] += tri[:, k]
    return t2, t3

def knots(iso):
    x = np.asarray(iso.X_thresholds_); y = np.asarray(iso.y_thresholds_)
    return {"x": [round(float(v), 5) for v in x], "y": [round(float(v), 5) for v in y]}

def apply(k, p):
    return np.interp(p, k["x"], k["y"])

out = {"train": f"{START}..{CUT}", "test": f"{CUT}<..{END}"}
for stage in ("pre", "post"):
    rids, dates, P = preds(stage)
    A = np.array([[rk.get((int(r), l + 1), np.nan) for l in range(6)] for r in rids])
    ok = ~np.isnan(A).any(1)
    rids, dates, P, A = rids[ok], dates[ok], P[ok], A[ok]
    t2, t3 = place(P)
    tr, te = dates <= CUT, dates > CUT
    order = np.argsort(-P, 1); MK = ["◎", "○", "▲", "△", "5位", "6位"]
    st = {"n_train": int(tr.sum()), "n_test": int(te.sum())}
    final = {}
    for name, T, y in (("top2", t2, A <= 2), ("top3", t3, A <= 3)):
        iso = IsotonicRegression(y_min=0, y_max=1, out_of_bounds="clip").fit(T[tr].ravel(), y[tr].ravel().astype(float))
        k = knots(iso)
        C = apply(k, T)
        rows = []
        for m in range(6):
            ln = order[:, m]; ii = np.arange(len(rids))
            sel = te
            rows.append({"mark": MK[m], "raw": round(float(T[ii, ln][sel].mean()), 4), "cal": round(float(C[ii, ln][sel].mean()), 4),
                         "act": round(float(y[ii, ln][sel].mean()), 4)})
        # 全体の当てはまり（Brier）
        st[name] = {"by_mark_test": rows,
                    "brier_raw": round(float(((T[te] - y[te]) ** 2).mean()), 5), "brier_cal": round(float(((C[te] - y[te]) ** 2).mean()), 5)}
        iso_all = IsotonicRegression(y_min=0, y_max=1, out_of_bounds="clip").fit(T.ravel(), y.ravel().astype(float))
        final[name] = knots(iso_all)
    out[stage] = st
    meta = {"stage": stage, "made": "2026-12-14", "fit": f"{START}..{END}", "n_races": int(len(rids)),
            "note": "AIの2連対・3連対確率（Plackett-Luce）→実際の割合。isotonic。表示専用。analysis/ui_stage3/place_calib.py"}
    (W / f"ml/models_hitrate/place_{stage}.json").write_text(json.dumps({**meta, **final}, ensure_ascii=False), encoding="utf-8")
(W / "analysis/ui_stage3/place_calib.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=1))
