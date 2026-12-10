"""前向き記録用の本番モデル3つを全期間で学習して ml/models/paper/ に保存。"""
import json, pickle, sys
from datetime import datetime
from pathlib import Path
import numpy as np, pandas as pd, lightgbm as lgb
from sklearn.isotonic import IsotonicRegression
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ml.features import feature_columns, parse_st
from ml.paper_features import *
W = Path("analysis/wf"); M = Path("ml/models/paper"); M.mkdir(parents=True, exist_ok=True)
meta = {"trained_at": datetime.now().isoformat(), "rule": RULE}
def fit(params, X, y, init, va, rounds=3000, es=100):
    d1 = lgb.Dataset(X[~va], y[~va], init_score=None if init is None else init[~va])
    d2 = lgb.Dataset(X[va], y[va], init_score=None if init is None else init[va], reference=d1)
    b = lgb.train(params, d1, rounds, valid_sets=[d2], callbacks=[lgb.early_stopping(es, verbose=False)])
    it = max(b.best_iteration, 20)
    b2 = lgb.train(params, lgb.Dataset(X, y, init_score=init), it)
    return b, b2, it
# 1) pre
df = pd.read_parquet(W / "features_pre_all.parquet"); feats = feature_columns(df)
ids = df[["race_id", "race_date"]].drop_duplicates().sort_values(["race_date", "race_id"]).race_id.to_numpy()
va = df.race_id.isin(set(ids[int(len(ids) * 0.9):])).to_numpy()
pp = dict(objective="binary", num_leaves=63, learning_rate=0.05, feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, min_data_in_leaf=100, verbose=-1)
d1 = lgb.Dataset(df.loc[~va, feats], df.loc[~va, "is_win"]); d2 = lgb.Dataset(df.loc[va, feats], df.loc[va, "is_win"], reference=d1)
pre = lgb.train(pp, d1, 3000, valid_sets=[d2], callbacks=[lgb.early_stopping(100, verbose=False)])
iso = IsotonicRegression(out_of_bounds="clip").fit(pre.predict(df.loc[va, feats], num_iteration=pre.best_iteration), df.loc[va, "is_win"])
pre.save_model(str(M / "pre.txt"), num_iteration=pre.best_iteration); (M / "pre_iso.pkl").write_bytes(pickle.dumps(iso))
meta["pre"] = {"features": feats, "iter": pre.best_iteration, "data_to": str(df.race_date.max())}
print("pre", pre.best_iteration, flush=True)
# 2) adj (艇単位)
z = np.load(W / "boards.npz", allow_pickle=True); z2 = np.load(W / "boards2.npz", allow_pickle=True)
rid = z["rid"].astype(int); dates = z["dates"].astype(str); O60 = z["O60"]; win = z["win"]; amt = z["amt"]; N = len(rid)
q60 = mkt(O60); q0 = mkt(z2["O0"]); q5 = mkt(z2["O5"]); q15 = mkt(z2["O15"])
m60, m0, m5, m15 = winp(q60), winp(q0), winp(q5), winp(q15)
P = pd.read_parquet(W / "wf_preds.parquet")
Pw = P.pivot(index="race_id", columns="lane", values="p").reindex(rid).to_numpy()
Y = P.pivot(index="race_id", columns="lane", values="is_win").reindex(rid).to_numpy()
be = pd.read_parquet(W / "before_entry.parquet"); be["st"] = be.ex_st.map(lambda s: parse_st(s)[0]); be["sf"] = be.ex_st.map(lambda s: parse_st(s)[1])
pv = lambda c: be.pivot(index="race_id", columns="lane", values=c).reindex(rid).reindex(columns=range(1, 7)).to_numpy().astype(float)
EX, TL, EC, ST, SF = pv("exhibition"), pv("tilt"), pv("ex_course"), pv("st"), pv("sf")
Fb = boat_features(m60, m0, m5, m15, Pw, EX, TL, EC, ST, SF)
ok = ~np.isnan(m60).any(1) & ~np.isnan(Y).any(1) & (win >= 0) & (np.nansum(Y, 1) == 1)
okr = np.repeat(ok, 6); mon = np.repeat(np.array([d[:7] for d in dates]), 6)
X = Fb[okr].reset_index(drop=True); y = Y.reshape(-1)[okr]; init = logit(m60.reshape(-1))[okr]; vam = (mon[okr] == max(mon[okr]))
ap = dict(objective="binary", learning_rate=0.02, num_leaves=15, min_data_in_leaf=400, feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, lambda_l2=10, verbose=-1)
_, adj, it = fit(ap, X, y, init, vam, 2000, 100); adj.save_model(str(M / "adj.txt")); meta["adj"] = {"iter": it}
print("adj", it, flush=True)
# 3) combo（Aはウォークフォワードの予測値で学習）
A = np.load(W / "adj_C_+before.npy")
mask = (O60 < 100) & ~np.isnan(O60) & (win >= 0)[:, None] & ~np.isnan(A).any(1)[:, None]
ri, ci = np.where(mask)
Fc = combo_features(ri, ci, q60, q0, q5, q15, O60, A, m60, Pw, EX, ST)
hit = np.zeros_like(O60, bool); hit[np.arange(N)[win >= 0], win[win >= 0]] = True
yc = hit[ri, ci].astype(int); ic = combo_init(q60[ri, ci]); monc = np.array([d[:7] for d in dates])[ri]
cp = dict(objective="binary", learning_rate=0.03, num_leaves=31, min_data_in_leaf=2000, feature_fraction=0.8, bagging_fraction=0.7, bagging_freq=1, lambda_l2=20, verbose=-1)
_, combo, it = fit(cp, Fc, yc, ic, monc == max(monc), 3000, 150); combo.save_model(str(M / "combo.txt")); meta["combo"] = {"iter": it, "train_months": sorted(set(monc))}
print("combo", it, flush=True)
(M / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8"); print("DONE")
