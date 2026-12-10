"""舟券太郎由来の特徴量（隣艇との展示差・内隣ST・選手別「実際−市場」残差）。
学習(analysis/train_paper_f.py)と前向き記録(ml/paper_rule_f.py)で共通。検証: reports/funaken_features_2026-12-10.md
選手別残差はアーカイブ(2017-03〜2025-11)から集計した ml/models/paper_f/racer_*stats.csv を使う。"""
from __future__ import annotations
from pathlib import Path
import numpy as np, pandas as pd

F_FEATS = ["t_in", "t_out", "alert_in", "alert_out", "beat_in", "sum_in", "in_tst", "in_tst_diff", "blocker",
           "r_res", "r_n", "r_res_tk", "r_res_al", "r_res_cc", "r_react"]
_DIR = Path(__file__).resolve().parent / "models" / "paper_f"
_RS = None
K = 50.0


def _stats():
    global _RS
    if _RS is None:
        rs = pd.read_csv(_DIR / "racer_stats.csv").set_index("reg")
        rc = pd.read_csv(_DIR / "racer_course_stats.csv"); rc["k"] = rc.reg * 10 + rc.crs
        _RS = (rs, rc.set_index("k"))
    return _RS


def funaken_features(EX, EC, ST, REG, AST) -> dict:
    """入力は (n,6) 配列（枠順）。EX=展示タイム, EC=展示進入コース, ST=展示ST, REG=登録番号, AST=平均ST。戻り値は名前→(n,6)。"""
    EX, EC, ST, REG, AST = [np.asarray(a, float) for a in (EX, EC, ST, REG, AST)]
    n = len(EX)
    EC2 = np.where(np.isnan(EC), np.arange(1, 7), EC).astype(int)
    dup = np.array([len(set(r)) < 6 for r in EC2]); EC2[dup] = np.arange(1, 7)
    order = np.argsort(EC2, 1); ri = np.arange(n)[:, None]; inv = np.argsort(order, 1)
    Tc, Sc, Ac = EX[ri, order], ST[ri, order], AST[ri, order]
    pad = lambda M: np.concatenate([np.full((n, 1), np.nan), M, np.full((n, 1), np.nan)], 1)
    back = lambda M: M[ri, inv]
    Tp, Sp, Ap = pad(Tc), pad(Sc), pad(Ac)
    t_in = back(Tp[:, 0:6] - Tc); t_out = back(Tp[:, 2:8] - Tc); in_tst = back(Sp[:, 0:6]); in_ast = back(Ap[:, 0:6])
    beat_in = np.zeros_like(Tc); sum_in = np.zeros_like(Tc)
    for j in range(6):
        for k in range(j):
            dd = Tc[:, k] - Tc[:, j]; beat_in[:, j] += (dd > 0); sum_in[:, j] += np.nan_to_num(dd)
    beat_in, sum_in = back(beat_in), back(sum_in)
    alert_in = (t_in >= 0.10).astype(float)
    rs, rc = _stats()
    def rmap(col, ncol):
        r = rs.reindex(REG.reshape(-1))
        return (r[col].fillna(0) / (r[ncol].fillna(0) + K)).to_numpy().reshape(n, 6), r[ncol].fillna(0).to_numpy().reshape(n, 6)
    r_res, r_n = rmap("res", "n"); r_res_tk, _ = rmap("res_tk", "n_tk"); r_res_al, _ = rmap("res_al", "n_al")
    c = rc.reindex((REG * 10 + EC2).reshape(-1))
    r_res_cc = (c.res.fillna(0) / (c.n.fillna(0) + K)).to_numpy().reshape(n, 6)
    with np.errstate(invalid="ignore"):
        blocker = ((alert_in == 1) & ((in_ast <= AST - 0.02) | (in_tst - ST <= -0.03))).astype(float)
    return {"t_in": t_in, "t_out": t_out, "alert_in": alert_in, "alert_out": (t_out >= 0.10).astype(float),
            "beat_in": beat_in, "sum_in": sum_in, "in_tst": in_tst, "in_tst_diff": in_tst - ST, "blocker": blocker,
            "r_res": r_res, "r_n": r_n, "r_res_tk": r_res_tk, "r_res_al": r_res_al, "r_res_cc": r_res_cc, "r_react": r_res_tk - r_res}


def boat_features_f(base_df: pd.DataFrame, ff: dict) -> pd.DataFrame:
    """既存 boat_features の DataFrame に舟券太郎特徴量の列を足す（n*6行）。"""
    out = base_df.copy()
    for k in F_FEATS:
        out[k] = np.asarray(ff[k], float).reshape(-1)
    return out


def reg_ast(conn, race_ids) -> tuple:
    """program_entry/racer から (n,6) の登録番号と平均STを返す。"""
    ids = list(map(int, race_ids))
    if len(ids) <= 500:
        q = ",".join("?" * len(ids))
        pe = pd.read_sql_query(f"SELECT race_id, lane, reg_no FROM program_entry WHERE race_id IN ({q})", conn, params=ids)
    else:
        pe = pd.read_sql_query("SELECT race_id, lane, reg_no FROM program_entry", conn); pe = pe[pe.race_id.isin(set(ids))]
    rc = pd.read_sql_query("SELECT reg_no, avg_st FROM racer", conn)
    pe = pe.merge(rc, on="reg_no", how="left")
    pv = lambda c: pe.pivot(index="race_id", columns="lane", values=c).reindex(ids).reindex(columns=range(1, 7)).to_numpy().astype(float)
    return pv("reg_no"), pv("avg_st")
