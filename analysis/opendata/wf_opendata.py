"""Open API 取り込みの効果検証（月次ウォークフォワード、wf_step2.py＋wf_combo.py と同じ手順・同じパラメータ）。
V0 現行：既存 boards のレースのみ・現行特徴量（paper ルールの再現）
V1 結果補完：本番で結果が欠けていたレースを Open API で補完して追加・現行特徴量
V2 補完＋新特徴量：V1 に気象・部品交換・プロペラ・調整重量・F/L回数・平均ST・3連対率・節日程などを追加
評価ルールは paper と同じ「オッズ30倍未満かつ 補正確率×オッズ>1.0 を各100円」＋近傍条件。"""
import json, sys, gc
from pathlib import Path
import numpy as np, pandas as pd, lightgbm as lgb
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ml.features import parse_st
from ml.trifecta import COMBOS
W = Path("analysis/wf"); OD = Path("analysis/opendata")
PA = np.array([int(x[0]) - 1 for x in COMBOS]); PB = np.array([int(x[2]) - 1 for x in COMBOS]); PC = np.array([int(x[4]) - 1 for x in COMBOS])
L = np.log
z = np.load(W / "boards.npz", allow_pickle=True); z2 = np.load(W / "boards2.npz", allow_pickle=True); e = np.load(OD / "extra_boards.npz", allow_pickle=True)
rid = np.r_[z["rid"].astype(int), e["rid"].astype(int)]; dates = np.r_[z["dates"].astype(str), e["dates"].astype(str)]
O60 = np.r_[z["O60"], e["O60"]]; O0 = np.r_[z2["O0"], e["O0"]]; O5 = np.r_[z2["O5"], e["O5"]]; O15 = np.r_[z2["O15"], e["O15"]]
win = np.r_[z["win"], e["win"]].astype(int); amt = np.r_[z["amt"], e["amt"]].astype(float)
extra = np.r_[np.zeros(len(z["rid"]), bool), np.ones(len(e["rid"]), bool)]
N = len(rid); mon_r = np.array([d[:7] for d in dates])
print("races base", (~extra).sum(), "extra", extra.sum(), flush=True)
def mkt(O):
    q = np.where(np.isnan(O) | (O <= 0), 0, 1 / np.where(np.isnan(O) | (O <= 0), 1, O)); s = q.sum(1, keepdims=True); s[s == 0] = np.nan; return q / s
def winp(q): return np.stack([np.nansum(q[:, PA == l], 1) for l in range(6)], 1)
q60 = mkt(O60); q0 = mkt(O0); q5 = mkt(O5); q15 = mkt(O15)
m60, m0, m5, m15 = winp(q60), winp(q0), winp(q5), winp(q15)
P = pd.read_parquet(W / "wf_preds.parquet")
Pw = P.pivot(index="race_id", columns="lane", values="p").reindex(rid).reindex(columns=range(1, 7)).to_numpy()
Y = np.zeros((N, 6)); Y[np.arange(N), PA[win]] = 1
be = pd.read_parquet(OD / "feat_before_entry.parquet"); be["st"] = be.ex_st.map(lambda s: parse_st(s)[0]); be["sf"] = be.ex_st.map(lambda s: parse_st(s)[1])
def piv(df, col): return df.pivot(index="race_id", columns="lane", values=col).reindex(rid).reindex(columns=range(1, 7)).to_numpy().astype(float)
EX, TL, EC, ST, SF = (piv(be, k) for k in ["exhibition", "tilt", "ex_course", "st", "sf"])
bi = pd.read_parquet(OD / "feat_before_info.parquet").drop_duplicates("race_id").set_index("race_id").reindex(rid)
fa = pd.read_parquet(OD / "feat_api.parquet")
API = {k: piv(fa, k) for k in ["f_count", "l_count", "avg_st", "nat_top3", "loc_top3", "motor_top3", "boat_top3", "weight_adj", "new_propeller", "parts_count"]}
rac = fa.drop_duplicates("race_id").set_index("race_id").reindex(rid)
wd = bi.wind_dir_code.to_numpy(float); ws = bi.wind_speed_m.to_numpy(float)
# 風向は「スタートラインに対する相対方位」。3〜7=追い風、11〜15=向かい風、17=無風、その他=横風（Open API のコード表に準拠）
wcat = np.where(np.isnan(wd), np.nan, np.where(wd == 17, 0, np.where((wd >= 3) & (wd <= 7), 1, np.where((wd >= 11) & (wd <= 15), -1, 0.5))))
R6 = lambda v: np.repeat(np.asarray(v, float)[:, None], 6, 1)
eps = 1e-6
exmin = np.nanmin(np.where(np.isnan(EX), 99, EX), 1, keepdims=True); exmin[exmin == 99] = np.nan
stmin = np.nanmin(np.where(np.isnan(ST), 99, ST), 1, keepdims=True); stmin[stmin == 99] = np.nan
with np.errstate(all="ignore"): exmean = np.nanmean(EX, 1, keepdims=True)
boat = {
 "lane": np.tile(np.arange(1, 7), (N, 1)), "lm60": L(m60 + eps), "rank60": (-m60).argsort(1).argsort(1),
 "d_0_60": L(m60 + eps) - L(m0 + eps), "d_5_60": L(m60 + eps) - L(m5 + eps), "d_15_60": L(m60 + eps) - L(m15 + eps),
 "lmodel_vs_mkt": L(Pw + eps) - L(m60 + eps), "lmodel": L(Pw + eps),
 "ex": EX, "ex_rank": np.argsort(np.argsort(np.nan_to_num(EX, nan=9), 1), 1), "ex_dbest": EX - exmin, "ex_dmean": EX - exmean,
 "tilt": TL, "excourse_diff": EC - np.arange(1, 7), "ex_st": ST, "ex_st_dbest": ST - stmin, "ex_st_f": SF,
 # ---- 新特徴量
 "wind_speed": R6(ws), "wind_cat": R6(wcat), "wind_signed": R6(ws * np.nan_to_num(np.where(np.abs(wcat) == 1, wcat, 0))), "wave": R6(bi.wave_cm),
 "air_water": R6(bi.temp_c - bi.water_temp_c),
 "f_count": API["f_count"], "l_count": API["l_count"], "avg_st": API["avg_st"], "avg_st_rel": API["avg_st"] - np.nanmean(API["avg_st"], 1, keepdims=True),
 "nat_top3": API["nat_top3"], "loc_top3": API["loc_top3"], "motor_top3": API["motor_top3"], "boat_top3": API["boat_top3"],
 "weight_adj": API["weight_adj"], "new_prop": API["new_propeller"], "parts_count": API["parts_count"],
 "day_number": R6(rac.day_number), "grade_number": R6(rac.grade_number),
}
BASE_B = ["lane", "lm60", "rank60", "d_0_60", "d_5_60", "d_15_60", "lmodel_vs_mkt", "lmodel", "ex", "ex_rank", "ex_dbest", "ex_dmean", "tilt", "excourse_diff", "ex_st", "ex_st_dbest", "ex_st_f"]
NEW_B = [k for k in boat if k not in BASE_B]
flat = pd.DataFrame({k: np.asarray(v, float).reshape(-1) for k, v in boat.items()}).astype("float32")
flat["race_i"] = np.repeat(np.arange(N), 6); flat["y"] = Y.reshape(-1); flat["mon"] = np.repeat(mon_r, 6)
mc = np.clip(m60.reshape(-1), 1e-4, 1 - 1e-4); flat["init"] = L(mc / (1 - mc))
valid = ~np.isnan(m60).any(1) & (win >= 0)
AP = dict(objective="binary", learning_rate=0.02, num_leaves=15, min_data_in_leaf=400, feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, lambda_l2=10, verbose=-1)
CP = dict(objective="binary", learning_rate=0.03, num_leaves=31, min_data_in_leaf=2000, feature_fraction=0.8, bagging_fraction=0.7, bagging_freq=1, lambda_l2=20, verbose=-1)
def run_adj(fs, use):
    f = flat[np.repeat(valid & use, 6)]; months = sorted(f.mon.unique()); A = np.full((N, 6), np.nan); imp = None
    for m in months[1:]:
        hist = f[f.mon < m]; te = f[f.mon == m]; hm = sorted(hist.mon.unique()); va = (hist.mon == hm[-1]).to_numpy()
        if len(hm) < 2: va = (hist.race_i >= hist.race_i.quantile(0.8)).to_numpy()
        dtr = lgb.Dataset(hist.loc[~va, fs], hist.loc[~va, "y"], init_score=hist.loc[~va, "init"])
        dva = lgb.Dataset(hist.loc[va, fs], hist.loc[va, "y"], init_score=hist.loc[va, "init"], reference=dtr)
        b = lgb.train(AP, dtr, 2000, valid_sets=[dva], callbacks=[lgb.early_stopping(100, verbose=False)])
        sc = b.predict(te[fs], raw_score=True, num_iteration=b.best_iteration) + te["init"].to_numpy()
        A[te.race_i.to_numpy(), te.lane.to_numpy().astype(int) - 1] = 1 / (1 + np.exp(-sc))
        g = pd.Series(b.feature_importance("gain"), index=fs); imp = g if imp is None else imp + g
    return A / np.nansum(A, 1, keepdims=True), (imp / imp.sum()).sort_values(ascending=False)
def combo_frame(A, ri, ci, newf):
    radj = L(A / m60); exr = np.argsort(np.argsort(np.nan_to_num(EX, nan=9), 1), 1).astype(float); exd = EX - exmin; std = ST - stmin
    g = lambda M, pos: M[ri, pos[ci]]; E = 1e-7
    F = {"lq60": L(q60[ri, ci] + E), "lodds": L(O60[ri, ci]),
         "d0": L(q60[ri, ci] + E) - L(q0[ri, ci] + E), "d5": L(q60[ri, ci] + E) - L(q5[ri, ci] + E), "d15": L(q60[ri, ci] + E) - L(q15[ri, ci] + E),
         "la": PA[ci], "lb": PB[ci], "lc": PC[ci], "radj_a": g(radj, PA), "radj_b": g(radj, PB), "radj_c": g(radj, PC),
         "pm_a": L(g(Pw, PA) + E) - L(g(m60, PA) + E), "pm_b": L(g(Pw, PB) + E) - L(g(m60, PB) + E), "pm_c": L(g(Pw, PC) + E) - L(g(m60, PC) + E),
         "exr_a": g(exr, PA), "exr_b": g(exr, PB), "exr_c": g(exr, PC), "exd_a": g(exd, PA), "exd_b": g(exd, PB), "exd_c": g(exd, PC),
         "std_a": g(std, PA), "std_b": g(std, PB), "std_c": g(std, PC)}
    if newf:
        F.update({"wind_speed": ws[ri], "wind_cat": wcat[ri], "wave": bi.wave_cm.to_numpy(float)[ri],
                  "parts_a": g(API["parts_count"], PA), "prop_a": g(API["new_propeller"], PA), "avgst_a": g(API["avg_st"], PA), "avgst_b": g(API["avg_st"], PB),
                  "motor3_a": g(API["motor_top3"], PA), "motor3_b": g(API["motor_top3"], PB)})
    return pd.DataFrame(F).astype("float32")
hitm = np.zeros_like(O60, bool); hitm[np.arange(N), win] = True
def run_combo(A, newf):
    mask = (O60 < 100) & ~np.isnan(O60) & ~np.isnan(A).any(1)[:, None]
    ri, ci = np.where(mask); F = combo_frame(A, ri, ci, newf); y = hitm[ri, ci].astype(int); mon = mon_r[ri]
    init = np.clip(q60[ri, ci], 1e-5, 0.9); init = L(init / (1 - init)); months = sorted(set(mon)); padj = np.full(len(y), np.nan); imp = None
    for m in months[1:]:
        h = (mon < m); t = mon == m; hm = sorted(set(mon[h]))
        if len(hm) < 2: continue
        va = h & (mon == hm[-1]); tr = h & ~va
        b = lgb.train(CP, lgb.Dataset(F[tr], y[tr], init_score=init[tr]), 3000,
                      valid_sets=[lgb.Dataset(F[va], y[va], init_score=init[va])], callbacks=[lgb.early_stopping(150, verbose=False)])
        padj[t] = 1 / (1 + np.exp(-(b.predict(F[t], raw_score=True, num_iteration=b.best_iteration) + init[t])))
        gi = pd.Series(b.feature_importance("gain"), index=F.columns); imp = gi if imp is None else imp + gi
        print("  combo", m, b.best_iteration, flush=True)
    return ri, ci, y, padj, (imp / imp.sum()).sort_values(ascending=False)
def evaluate(ri, ci, y, padj, subset):
    ok = ~np.isnan(padj) & subset[ri]; od = O60[ri, ci]; ev = padj * od; R = np.where(y == 1, amt[ri], 0.); mon = mon_r[ri]
    ll_m = float(-(y * L(q60[ri, ci] + 1e-7) + (1 - y) * L(1 - q60[ri, ci] + 1e-7))[ok].mean())
    ll_a = float(-(y * L(padj + 1e-7) + (1 - y) * L(1 - padj + 1e-7))[ok].mean())
    out = {"eval_races": int(len(np.unique(ri[ok]))), "logloss_market": round(ll_m, 5), "logloss_model": round(ll_a, 5), "rules": [], "bins": []}
    for lo, hi in [(0, 0.8), (0.8, 0.9), (0.9, 1.0), (1.0, 1.1), (1.1, 99)]:
        s = ok & (ev >= lo) & (ev < hi) & (od < 30)
        if s.sum(): out["bins"].append({"ev": [lo, hi], "bets": int(s.sum()), "roi": round(float(R[s].sum() / (s.sum() * 100)), 4)})
    for cap in [20, 30, 50]:
        for t_ in [0.95, 1.0, 1.05, 1.1]:
            s = ok & (ev > t_) & (od < cap)
            if s.sum() < 30: continue
            races = ri[s]; Sr = pd.Series(100.0, index=np.arange(s.sum())).groupby(races).sum(); Rr = pd.Series(R[s]).groupby(races).sum()
            rng = np.random.default_rng(0); bs = []
            for _ in range(1000):
                j = rng.choice(len(Sr), len(Sr)); bs.append(Rr.values[j].sum() / Sr.values[j].sum())
            dd = pd.DataFrame({"d": dates[races], "p": R[s] - 100}).sort_values("d", kind="stable").p.cumsum().to_numpy()
            mdd = float((np.maximum.accumulate(np.r_[0, dd]) - np.r_[0, dd]).max())
            out["rules"].append({"cap": cap, "ev_t": t_, "bets": int(s.sum()), "races": int(len(Sr)), "roi": round(float(R[s].sum() / (s.sum() * 100)), 4),
                "ci95": [round(float(np.percentile(bs, 2.5)), 3), round(float(np.percentile(bs, 97.5)), 3)], "hit_rate_bet": round(float(y[s].mean()), 4),
                "implied_prob_mkt": round(float(q60[ri, ci][s].mean()), 4), "implied_prob_1_over_odds": round(float((1 / od[s]).mean()), 4), "model_prob": round(float(padj[s].mean()), 4),
                "mdd_yen": int(mdd), "profit_yen": int(R[s].sum() - s.sum() * 100),
                "by_month": {mm: [int((s & (mon == mm)).sum()), round(float(R[s & (mon == mm)].sum() / max(1, (s & (mon == mm)).sum() * 100)), 3)] for mm in sorted(set(mon[ok]))}})
    return out
report = {}
VARS = {"V0_現行": (~extra, BASE_B, False), "V1_結果補完": (np.ones(N, bool), BASE_B, False), "V2_補完+新特徴量": (np.ones(N, bool), BASE_B + NEW_B, True)}
for tag, (use, fs, newf) in VARS.items():
    print(tag, flush=True)
    A, impA = run_adj(fs, use)
    okA = ~np.isnan(A).any(1) & valid & use; wl = PA[win]
    r = {"adj_logloss_market": round(float(-L(m60[okA, wl[okA]] + eps).mean()), 5), "adj_logloss_model": round(float(-L(A[okA, wl[okA]] + eps).mean()), 5),
         "adj_importance_top": {k: round(float(v), 4) for k, v in impA.head(15).items()}}
    ri, ci, y, padj, impC = run_combo(A, newf)
    r["combo_importance_top"] = {k: round(float(v), 4) for k, v in impC.head(15).items()}
    r["all"] = evaluate(ri, ci, y, padj, use)
    if tag != "V0_現行": r["base_races_only"] = evaluate(ri, ci, y, padj, ~extra); r["extra_races_only"] = evaluate(ri, ci, y, padj, extra)
    report[tag] = r
    main = [x for x in r["all"]["rules"] if x["cap"] == 30 and x["ev_t"] == 1.0]
    print(tag, r["adj_logloss_market"], r["adj_logloss_model"], r["all"]["logloss_market"], r["all"]["logloss_model"], main, flush=True)
    del A, ri, ci, y, padj; gc.collect()
    (OD / "wf_opendata.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print("DONE", flush=True)
