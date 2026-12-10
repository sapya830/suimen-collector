"""前向き記録の比較用モデル(F=舟券太郎特徴量入り)を学習して ml/models/paper_f/ に保存。
pre モデルは既存 ml/models/paper/ をそのまま使う。adj は既存特徴量＋F_FEATS、combo は wf_funaken の D 予測で学習。"""
import json, sys, sqlite3
from datetime import datetime
from pathlib import Path
import numpy as np, pandas as pd, lightgbm as lgb
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ml.features import parse_st
from ml.paper_features import *
from ml.paper_funaken import F_FEATS, funaken_features, boat_features_f, reg_ast
W = Path("analysis/wf"); M = Path("ml/models/paper_f"); M.mkdir(parents=True, exist_ok=True)
meta = {"trained_at": datetime.now().isoformat(), "rule": RULE, "variant": "F_funaken", "pre_from": "ml/models/paper"}
def fit(params, X, y, init, va, rounds=3000, es=100):
    d1 = lgb.Dataset(X[~va], y[~va], init_score=init[~va]); d2 = lgb.Dataset(X[va], y[va], init_score=init[va], reference=d1)
    b = lgb.train(params, d1, rounds, valid_sets=[d2], callbacks=[lgb.early_stopping(es, verbose=False)])
    it = max(b.best_iteration, 20)
    return lgb.train(params, lgb.Dataset(X, y, init_score=init), it), it
z = np.load(W / "boards.npz", allow_pickle=True); z2 = np.load(W / "boards2.npz", allow_pickle=True)
rid = z["rid"].astype(int); dates = z["dates"].astype(str); O60 = z["O60"]; win = z["win"]; N = len(rid)
q60 = mkt(O60); q0 = mkt(z2["O0"]); q5 = mkt(z2["O5"]); q15 = mkt(z2["O15"])
m60, m0, m5, m15 = winp(q60), winp(q0), winp(q5), winp(q15)
P = pd.read_parquet(W / "wf_preds.parquet")
Pw = P.pivot(index="race_id", columns="lane", values="p").reindex(rid).to_numpy()
Y = P.pivot(index="race_id", columns="lane", values="is_win").reindex(rid).to_numpy()
be = pd.read_parquet(W / "before_entry.parquet"); be["st"] = be.ex_st.map(lambda s: parse_st(s)[0]); be["sf"] = be.ex_st.map(lambda s: parse_st(s)[1])
pv = lambda c: be.pivot(index="race_id", columns="lane", values=c).reindex(rid).reindex(columns=range(1, 7)).to_numpy().astype(float)
EX, TL, EC, ST, SF = pv("exhibition"), pv("tilt"), pv("ex_course"), pv("st"), pv("sf")
con = sqlite3.connect("file:suimen.db?mode=ro", uri=True); REG, AST = reg_ast(con, rid)
Fb = boat_features_f(boat_features(m60, m0, m5, m15, Pw, EX, TL, EC, ST, SF), funaken_features(EX, EC, ST, REG, AST))
ok = ~np.isnan(m60).any(1) & ~np.isnan(Y).any(1) & (win >= 0) & (np.nansum(Y, 1) == 1)
okr = np.repeat(ok, 6); mon = np.repeat(np.array([d[:7] for d in dates]), 6)
X = Fb[okr].reset_index(drop=True); y = Y.reshape(-1)[okr]; init = logit(m60.reshape(-1))[okr]; vam = (mon[okr] == max(mon[okr]))
ap = dict(objective="binary", learning_rate=0.02, num_leaves=15, min_data_in_leaf=400, feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, lambda_l2=10, verbose=-1)
adj, it = fit(ap, X, y, init, vam, 2000, 100); adj.save_model(str(M / "adj.txt")); meta["adj"] = {"iter": it, "features": list(X.columns)}
print("adj", it, flush=True)
A = np.load(W / "adjF_D_+funaken.npy")
mask = (O60 < 100) & ~np.isnan(O60) & (win >= 0)[:, None] & ~np.isnan(A).any(1)[:, None]
ri, ci = np.where(mask)
Fc = combo_features(ri, ci, q60, q0, q5, q15, O60, A, m60, Pw, EX, ST)
hit = np.zeros_like(O60, bool); hit[np.arange(N)[win >= 0], win[win >= 0]] = True
yc = hit[ri, ci].astype(int); ic = combo_init(q60[ri, ci]); monc = np.array([d[:7] for d in dates])[ri]
cp = dict(objective="binary", learning_rate=0.03, num_leaves=31, min_data_in_leaf=2000, feature_fraction=0.8, bagging_fraction=0.7, bagging_freq=1, lambda_l2=20, verbose=-1)
combo, it = fit(cp, Fc, yc, ic, monc == max(monc), 3000, 150); combo.save_model(str(M / "combo.txt")); meta["combo"] = {"iter": it, "train_months": sorted(set(monc))}
print("combo", it, flush=True)
(M / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8"); print("DONE")
