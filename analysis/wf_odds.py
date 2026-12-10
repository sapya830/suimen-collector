"""項目1: 締切前オッズ時系列の特徴量で市場確率を補正（月次ウォークフォワード、乱数シード5通り）。
土台は analysis/opendata/wf_opendata.py（結果補完済み 21,009レース、同じ手順・同じ評価）。
V1 基準（既存特徴量：オッズ変化は 最初/15分/5分→60秒前 のみ）
V3 基準＋オッズ時系列（10分/3分/2分前の変化、直近10分の傾き、変化のばらつき、幅、スナップショット数、鮮度、組み合わせ単位の2分/3分/10分前からの変化）
V4 市場とオッズ時系列だけ（モデル確率・直前情報なし）"""
import json, gc, sys
from pathlib import Path
src = Path("analysis/opendata/wf_opendata.py").read_text(encoding="utf-8").split("report = {}")[0]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
exec(src)
b3 = np.load(W / "boards3.npz"); assert (b3["rid"] == rid).all()
MW = b3["MW"].astype(float); STS = b3["ST"].astype(float)
m10, m3, m2 = MW[:, 2], MW[:, 4], MW[:, 5]
q10, q3, q2 = mkt(b3["B600"].astype(float)), mkt(b3["B180"].astype(float)), mkt(b3["B120"].astype(float))
lm = lambda M: L(M + eps)
odds_b = {"d_10_60": lm(m60) - lm(m10), "d_3_60": lm(m60) - lm(m3), "d_2_60": lm(m60) - lm(m2),
          "slope10": STS[:, :, 0], "vol": STS[:, :, 1], "rng": STS[:, :, 2],
          "nsnap": R6(b3["NS"]), "lag60": R6(b3["LAG"]),
          "d_rank_0_60": (-m0).argsort(1).argsort(1) - (-m60).argsort(1).argsort(1),
          "d_10_60_rel": (lm(m60) - lm(m10)) - np.nanmean(lm(m60) - lm(m10), 1, keepdims=True)}
for k, v in odds_b.items(): flat[k] = np.asarray(v, float).reshape(-1).astype("float32")
ODDS_B = list(odds_b)
_cf = combo_frame
def combo_frame(A, ri, ci, newf):
    F = _cf(A, ri, ci, False)
    if newf:
        E = 1e-7; g = lambda M, pos: M[ri, pos[ci]]
        F["d2"] = L(q60[ri, ci] + E) - L(q2[ri, ci] + E); F["d3"] = L(q60[ri, ci] + E) - L(q3[ri, ci] + E); F["d10"] = L(q60[ri, ci] + E) - L(q10[ri, ci] + E)
        F["slope_a"] = g(STS[:, :, 0], PA); F["slope_b"] = g(STS[:, :, 0], PB); F["vol_a"] = g(STS[:, :, 1], PA)
        F["nsnap"] = b3["NS"][ri].astype(float); F["lag60"] = b3["LAG"][ri].astype(float)
        F = F.astype("float32")
    if newf == "mkt":
        F = F.drop(columns=[c for c in F.columns if c.startswith(("pm_", "exr_", "exd_", "std_"))])
    return F
MKT_B = ["lane", "lm60", "rank60", "d_0_60", "d_5_60", "d_15_60"]
VARS = {"V1_基準": (BASE_B, False), "V3_基準+オッズ時系列": (BASE_B + ODDS_B, True), "V4_市場+オッズ時系列のみ": (MKT_B + ODDS_B, "mkt")}
use = np.ones(N, bool); out = {"n_races": int(N)}
def main_rule(r): return [x for x in r["rules"] if x["cap"] == 30 and x["ev_t"] == 1.0][0]
OUTF = Path("analysis/wf/wf_odds.json")
for seed in [1, 2, 3, 4, 5]:
    AP["seed"] = seed; CP["seed"] = seed
    for tag, (fs, newf) in VARS.items():
        A, impA = run_adj(fs, use)
        okA = ~np.isnan(A).any(1) & valid; wl = PA[win]
        ri, ci, y, padj, impC = run_combo(A, newf)
        r = evaluate(ri, ci, y, padj, use)
        res = {"adj_ll_market": round(float(-L(m60[okA, wl[okA]] + eps).mean()), 5), "adj_ll_model": round(float(-L(A[okA, wl[okA]] + eps).mean()), 5),
               "logloss_market": r["logloss_market"], "logloss_model": r["logloss_model"], "bins": r["bins"], "rules": r["rules"]}
        if seed == 1:
            res["adj_imp"] = {k: round(float(v), 4) for k, v in impA.head(12).items()}; res["combo_imp"] = {k: round(float(v), 4) for k, v in impC.head(12).items()}
        out.setdefault(tag, {})[seed] = res
        mr = main_rule(r); print(seed, tag, res["adj_ll_model"], r["logloss_model"], {k: mr[k] for k in ["bets", "roi", "mdd_yen"]}, flush=True)
        del A, ri, ci, y, padj; gc.collect()
        OUTF.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print("DONE", flush=True)
