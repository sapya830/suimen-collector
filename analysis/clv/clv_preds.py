"""CLV検証用：wf_baseline の月次WF予測を 2026-12-11 まで延ばす（読み取りのみ）。
wf_preds.parquet は 2026-12-08 までしか無いので、wf_baseline と同じ手順・同じパラメータで12月モデル（学習＝12/1より前）を作り直し、
12月の全レース（12/1〜12/11）を予測する。12/1〜12/8 が既存の wf_preds と一致すること（再現性）を確認してから使う。
実行（main のディレクトリで）: ./.venv/bin/python3 -u <this>
出力: analysis/wf/clv/preds_jul_dec11.parquet（7〜11月は既存 wf_preds、12月は作り直し）、preds_check.json
"""
import json, sqlite3, sys, time
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np, pandas as pd
import lightgbm as lgb
from sklearn.isotonic import IsotonicRegression
sys.path.insert(0, "/mnt/c/Users/saqya/suimen-collector")
from ml.features import build_features, feature_columns

OUT = Path("analysis/wf/clv"); OUT.mkdir(parents=True, exist_ok=True)
T0 = time.time()
def log(*a): print(f"[{time.time()-T0:7.0f}s]", *a, flush=True)

conn = sqlite3.connect("file:suimen.db?mode=ro", uri=True, timeout=60); conn.execute("PRAGMA busy_timeout=60000")
df = pd.read_parquet("analysis/wf/features_pre_all.parquet")
ids = [r[0] for r in conn.execute("select id from race where race_date between '2026-12-09' and '2026-12-11'")]
new = build_features(conn, stage="pre", race_ids=ids)
log("cached", df.shape, "new", new.shape, new.race_date.min(), new.race_date.max())
feats = feature_columns(df)
assert feature_columns(new) == feats, "feature columns differ"
df = pd.concat([df, new[df.columns]], ignore_index=True)
params = dict(objective="binary", metric="binary_logloss", num_leaves=63, learning_rate=0.05,
              feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, min_data_in_leaf=100, verbose=-1)
start, nxt = "2026-12-01", "2027-01-01"
hist = df[df.race_date < start]; te = df[(df.race_date >= start) & (df.race_date < nxt)]
rids = hist[["race_id", "race_date"]].drop_duplicates().sort_values(["race_date", "race_id"]).race_id.to_numpy()
cut = int(len(rids) * 0.9); va_ids = set(rids[cut:])
va = hist.race_id.isin(va_ids); tr = ~va
dtr = lgb.Dataset(hist.loc[tr, feats], label=hist.loc[tr, "is_win"])
dva = lgb.Dataset(hist.loc[va, feats], label=hist.loc[va, "is_win"], reference=dtr)
mdl = lgb.train(params, dtr, 3000, valid_sets=[dva], callbacks=[lgb.early_stopping(100, verbose=False)])
iso = IsotonicRegression(out_of_bounds="clip").fit(mdl.predict(hist.loc[va, feats], num_iteration=mdl.best_iteration), hist.loc[va, "is_win"])
p = iso.predict(mdl.predict(te[feats], num_iteration=mdl.best_iteration))
t = te[["race_id", "race_date", "jcd", "race_no", "lane", "is_win"]].copy(); t["p"] = p
t["p"] = t.p / t.groupby("race_id").p.transform("sum")
log("dec model iter", mdl.best_iteration, "races", t.race_id.nunique())
old = pd.read_parquet("analysis/wf/wf_preds.parquet")
o12 = old[old.race_date >= start].merge(t[["race_id", "lane", "p"]], on=["race_id", "lane"], suffixes=("_old", "_new"))
chk = {"dec_rows_compared": int(len(o12)), "max_abs_diff": float((o12.p_old - o12.p_new).abs().max()),
       "mean_abs_diff": float((o12.p_old - o12.p_new).abs().mean()), "best_iter": int(mdl.best_iteration),
       "new_races_1209_1211": int(t[t.race_date >= "2026-12-09"].race_id.nunique())}
log(chk)
(OUT / "preds_check.json").write_text(json.dumps(chk, indent=1))
P = pd.concat([old[old.race_date < start], t], ignore_index=True)
P.to_parquet(OUT / "preds_jul_dec11.parquet")
log("DONE", P.race_date.min(), P.race_date.max(), P.race_id.nunique())
