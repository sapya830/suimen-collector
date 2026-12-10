"""承認済み(saku, 2026-12-10 11:14 JST): post モデルを学び直し版(補正なし)に差し替える。
バックアップ: ml/models/*_post.*.bak_20261210
"""
import json, pickle, shutil, sys
from pathlib import Path
import numpy as np
from sklearn.isotonic import IsotonicRegression

M = Path("ml/models"); C = Path("analysis/wf/post_retrain/model")
for f in ("model_post.txt", "calibrator_post.pkl", "features_post.json", "metrics_post.json"):
    src = M / f; bak = M / (f + ".bak_20261210")
    if src.exists() and not bak.exists():
        shutil.copy2(src, bak)
shutil.copy2(C / "model_post.txt", M / "model_post.txt")
shutil.copy2(C / "features_post.json", M / "features_post.json")
ident = IsotonicRegression(out_of_bounds="clip").fit([0.0, 1.0], [0.0, 1.0])  # 恒等（補正なし）
x = np.linspace(0, 1, 101); assert np.allclose(ident.predict(x), x)
(M / "calibrator_post.pkl").write_bytes(pickle.dumps(ident))
res = json.loads(Path("analysis/wf/post_retrain/result.json").read_text(encoding="utf-8"))
(M / "metrics_post.json").write_text(json.dumps({"source": "analysis/wf_post_retrain.py (2026-12-10)", "calibration": "none(identity)",
    "test": res["period"], "metrics": res["metrics"]["new_raw"], "market60": res["market60"]}, ensure_ascii=False, indent=2), encoding="utf-8")

sys.path.insert(0, ".")
from collector.db import connect
from ml.predict import predict_win_probs
conn = connect()
rid = conn.execute("SELECT id FROM race WHERE race_date='2026-12-10' AND jcd=16 AND race_no=2").fetchone()[0]
print("児島2R", predict_win_probs(conn, rid, "post")["p"].round(4).tolist())
