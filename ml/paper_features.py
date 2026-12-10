"""候補ルール（前向き記録用）の特徴量。学習(analysis/train_paper.py)と本番記録(ml/paper_rule.py)で共通。
入力はすべて (n,6) か (n,120) の配列。3連単の列順は ml.trifecta.COMBOS。"""
from __future__ import annotations
import numpy as np, pandas as pd
from ml.trifecta import COMBOS

PA = np.array([int(c[0]) - 1 for c in COMBOS])
PB = np.array([int(c[2]) - 1 for c in COMBOS])
PC = np.array([int(c[4]) - 1 for c in COMBOS])
EPS = 1e-6
BOAT_FEATS = ["lane", "lm60", "rank60", "d_0_60", "d_5_60", "d_15_60", "lmodel_vs_mkt", "lmodel",
              "ex", "ex_rank", "ex_dbest", "ex_dmean", "tilt", "excourse_diff", "ex_st", "ex_st_dbest", "ex_st_f"]
COMBO_FEATS = ["lq60", "lodds", "d0", "d5", "d15", "la", "lb", "lc", "radj_a", "radj_b", "radj_c",
               "pm_a", "pm_b", "pm_c", "exr_a", "exr_b", "exr_c", "exd_a", "exd_b", "exd_c", "std_a", "std_b", "std_c"]
RULE = {"odds_cap": 30.0, "ev_threshold": 1.0, "stake_yen": 100, "board_sec_before_close": 60}


def mkt(O):
    O = np.asarray(O, float)
    q = np.where(np.isnan(O) | (O <= 0), 0, 1 / np.where(np.isnan(O) | (O <= 0), 1, O))
    s = q.sum(1, keepdims=True); s[s == 0] = np.nan
    return q / s


def winp(q):
    return np.stack([np.nansum(q[:, PA == l], 1) for l in range(6)], 1)


def _nanmin(X):
    with np.errstate(all="ignore"):
        import warnings; warnings.simplefilter("ignore")
        return np.nanmin(X, 1, keepdims=True), np.nanmean(X, 1, keepdims=True)


def boat_features(m60, m0, m5, m15, Pw, EX, TL, EC, ST, SF) -> pd.DataFrame:
    """1着補正モデル用。戻り値は n*6 行（race順→lane順）。"""
    n = len(m60); L = np.log
    exmin, exmean = _nanmin(EX); stmin, _ = _nanmin(ST)
    rows = {
        "lane": np.tile(np.arange(1, 7), (n, 1)),
        "lm60": L(m60 + EPS), "rank60": (-m60).argsort(1).argsort(1),
        "d_0_60": L(m60 + EPS) - L(m0 + EPS), "d_5_60": L(m60 + EPS) - L(m5 + EPS), "d_15_60": L(m60 + EPS) - L(m15 + EPS),
        "lmodel_vs_mkt": L(Pw + EPS) - L(m60 + EPS), "lmodel": L(Pw + EPS),
        "ex": EX, "ex_rank": np.argsort(np.argsort(np.nan_to_num(EX, nan=9), 1), 1), "ex_dbest": EX - exmin, "ex_dmean": EX - exmean,
        "tilt": TL, "excourse_diff": EC - np.arange(1, 7), "ex_st": ST, "ex_st_dbest": ST - stmin, "ex_st_f": SF,
    }
    return pd.DataFrame({k: np.asarray(v, float).reshape(-1) for k, v in rows.items()})[BOAT_FEATS]


def logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4); return np.log(p / (1 - p))


def adj_probs(booster, m60, feats_df) -> np.ndarray:
    """1着補正: 市場logitを初期値に残差を足し、レース内で正規化。(n,6)"""
    init = logit(m60.reshape(-1))
    sc = booster.predict(feats_df, raw_score=True) + init
    e = (1 / (1 + np.exp(-sc))).reshape(-1, 6)
    return e / e.sum(1, keepdims=True)


def combo_features(ri, ci, q60, q0, q5, q15, O60, A, m60, Pw, EX, ST) -> pd.DataFrame:
    L = np.log
    radj = L(A / m60)
    exr = np.argsort(np.argsort(np.nan_to_num(EX, nan=9), 1), 1).astype(float)
    exmin, _ = _nanmin(EX); stmin, _ = _nanmin(ST)
    exd = EX - exmin; std = ST - stmin
    g = lambda M, pos: M[ri, pos[ci]]
    E = 1e-7
    return pd.DataFrame({
        "lq60": L(q60[ri, ci] + E), "lodds": L(O60[ri, ci]),
        "d0": L(q60[ri, ci] + E) - L(q0[ri, ci] + E), "d5": L(q60[ri, ci] + E) - L(q5[ri, ci] + E), "d15": L(q60[ri, ci] + E) - L(q15[ri, ci] + E),
        "la": PA[ci], "lb": PB[ci], "lc": PC[ci],
        "radj_a": g(radj, PA), "radj_b": g(radj, PB), "radj_c": g(radj, PC),
        "pm_a": L(g(Pw, PA) + E) - L(g(m60, PA) + E), "pm_b": L(g(Pw, PB) + E) - L(g(m60, PB) + E), "pm_c": L(g(Pw, PC) + E) - L(g(m60, PC) + E),
        "exr_a": g(exr, PA), "exr_b": g(exr, PB), "exr_c": g(exr, PC), "exd_a": g(exd, PA), "exd_b": g(exd, PB), "exd_c": g(exd, PC),
        "std_a": g(std, PA), "std_b": g(std, PB), "std_c": g(std, PC),
    }).astype("float32")[COMBO_FEATS]


def combo_init(q):
    q = np.clip(q, 1e-5, 0.9); return np.log(q / (1 - q))
