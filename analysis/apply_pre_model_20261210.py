"""承認済み(saku, 2026-12-10 11:40 JST): pre モデルを学び直し版(補正なし)に差し替える。
バックアップ: ml/models/*_pre.*.bak_20261210
"""
import json, pickle, shutil, sys
from pathlib import Path
import numpy as np
from sklearn.isotonic import IsotonicRegression

M = Path("ml/models"); C = Path("analysis/wf/pre_retrain/model")
for f in ("model_pre.txt", "calibrator_pre.pkl", "features_pre.json", "metrics_pre.json"):
    src = M / f; bak = M / (f + ".bak_20261210")
    if src.exists() and not bak.exists():
        shutil.copy2(src, bak)
shutil.copy2(C / "model_pre.txt", M / "model_pre.txt")
shutil.copy2(C / "features_pre.json", M / "features_pre.json")
ident = IsotonicRegression(out_of_bounds="clip").fit([0.0, 1.0], [0.0, 1.0])  # 恒等（補正なし）
x = np.linspace(0, 1, 101); assert np.allclose(ident.predict(x), x)
(M / "calibrator_pre.pkl").write_bytes(pickle.dumps(ident))
res = json.loads(Path("analysis/wf/pre_retrain/result.json").read_text(encoding="utf-8"))
(M / "metrics_pre.json").write_text(json.dumps({"source": "analysis/wf_retrain.py pre (2026-12-10)", "calibration": "none(identity)",
    "test": res["period"], "metrics": res["metrics"]["new_raw"], "market60": res["market60"]}, ensure_ascii=False, indent=2), encoding="utf-8")

sys.path.insert(0, ".")
from collector.db import connect
from ml.predict import predict_race
conn = connect()
rows = conn.execute("SELECT id FROM race WHERE race_date='2026-12-10' ORDER BY close_at DESC LIMIT 3").fetchall()
for (rid,) in rows:
    r = predict_race(conn, rid, stage="pre")
    print(rid, r.get("error"), [b["win_prob"] for b in r.get("boats", [])])
