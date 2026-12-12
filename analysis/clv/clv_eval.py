"""CLV検証の集計（2026-12-12 事前固定の実施要領どおり）。読み取りのみ。
- 対象: 3連単、2026-07-13〜2026-12-11。判断時刻: 締切30分前／10分前／3分前／60秒前（基準）。各時刻以前の最後の板。
- ルール: wf_baseline.py の基準ルール（月次WFモデルの3連単確率×その時刻のオッズ > 1.0 の目を各100円。オッズ上限なし）をパラメータ無変更で適用。
- CLV = 判断時オッズ ÷ 確定オッズ − 1（>0 は買った後に市場がその目へ寄った＝締切価格より良い値で入れた）。CLV勝率 = 確定オッズ < 判断時オッズ の割合。
- 内訳: 場別、開催区分（場×日の最初の締切<10:00 ならモーニング、最後の締切≥19:00 ならナイター、他は通常）、判断時オッズ帯（30未満／30以上100以下／100超）、月別。
- 参考行として「4時刻すべてに板があるレース」だけの比較も出す（判断材料にする比較は各時刻の全レースが主）。
実行（main のディレクトリで）: ./.venv/bin/python3 -u <this>
"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, "/mnt/c/Users/saqya/suimen-collector")
from ml.trifecta import trifecta_matrix

D = Path("analysis/wf/clv")
TAUS = ["30min", "10min", "3min", "60s"]
Z = [np.load(f, allow_pickle=True) for f in sorted(D.glob("boards_2026-*.npz"))]
cat = lambda k: np.concatenate([z[k] for z in Z])
rid, dates, jcd, close = cat("rid"), cat("dates").astype(str), cat("jcd"), cat("close").astype(str)
B, lead, win, amt = cat("B").astype(float), cat("lead"), cat("win"), cat("amt")
P = pd.read_parquet(D / "preds_jul_dec11.parquet")
Pw = P.pivot(index="race_id", columns="lane", values="p").reindex(rid)
M = trifecta_matrix(Pw.to_numpy())
ok = (win >= 0) & ~np.isnan(Pw.to_numpy()).any(1) & (dates >= "2026-07-13") & (dates <= "2026-12-11")
OF = B[:, 4, :]
# 開催区分
vd = pd.DataFrame({"d": dates, "j": jcd, "c": close})
g = vd.groupby(["d", "j"]).c.agg(["min", "max"])
sess_map = {k: ("night" if v["max"] >= "19:00" else ("morning" if v["min"] < "10:00" else "normal")) for k, v in g.iterrows()}
sess = np.array([sess_map[(d, j)] for d, j in zip(dates, jcd)])
mon = np.array([d[:7] for d in dates])
have = ~np.isnan(B[:, :4, :]).all(2)            # (N,4) その時刻に板があるか
common = have.all(1)
rng_seed = 0


def bets_at(k, mask=None):
    O = B[:, k, :]
    sel = (M * O > 1.0) & ~np.isnan(O) & ok[:, None]
    if mask is not None:
        sel &= mask[:, None]
    r, c = np.nonzero(sel)
    hit = (win[r] == c)
    ret = np.where(hit, amt[r], 0.0)
    q = np.where(np.isnan(O), 0, 1 / np.where(np.isnan(O), 1, O)); q = q / np.maximum(q.sum(1, keepdims=True), 1e-12)
    of = OF[r, c]
    return pd.DataFrame({"r": r, "c": c, "o": O[r, c], "of": of, "hit": hit, "ret": ret, "pm": M[r, c], "pq": q[r, c],
                         "d": dates[r], "jcd": jcd[r], "sess": sess[r], "mon": mon[r]})


def stats(b):
    if len(b) == 0:
        return {"bets": 0}
    rs = b.groupby("r").agg(s=("ret", "size"), ret=("ret", "sum"))
    S, R = rs.s.to_numpy() * 100.0, rs.ret.to_numpy()
    rng = np.random.default_rng(rng_seed)
    bs = [R[j].sum() / S[j].sum() for j in (rng.integers(0, len(S), len(S)) for _ in range(1000))]
    o = b.sort_values(["d", "r"]); pnl = o.ret.to_numpy() - 100; cum = np.cumsum(pnl)
    mdd = float((np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]).max())
    v = b[np.isfinite(b["of"]) & (b["of"] > 0)]
    clv = v.o / v["of"] - 1
    return {"races": int(len(rs)), "bets": int(len(b)), "roi": round(R.sum() / S.sum(), 4),
            "ci95": [round(float(np.percentile(bs, 2.5)), 3), round(float(np.percentile(bs, 97.5)), 3)],
            "hit_rate_bet": round(float(b.hit.mean()), 4), "hit_rate_race": round(float((rs.ret > 0).mean()), 4),
            "mean_model_p": round(float(b.pm.mean()), 4), "mean_market_p": round(float(b.pq.mean()), 4),
            "mean_inv_odds": round(float((1 / b.o).mean()), 4), "max_dd_yen": int(mdd),
            "clv_mean": round(float(clv.mean()), 4), "clv_median": round(float(clv.median()), 4),
            "clv_win_rate": round(float((v["of"] < v.o).mean()), 4), "clv_n": int(len(v))}


res = {"period": [str(dates[ok].min()), str(dates[ok].max())], "races_ok": int(ok.sum()),
       "board_coverage": {t: int((have[:, k] & ok).sum()) for k, t in enumerate(TAUS)},
       "board_lead_sec_median": {t: float(np.nanmedian(lead[ok, k])) for k, t in enumerate(TAUS)},
       "rule": "wf_baseline ev_60s t=1.0: 月次WFモデル確率×判断時オッズ>1.0、各100円、オッズ上限なし",
       "main": {}, "common_races_ref": {"races": int((common & ok).sum())}, "by_jcd": {}, "by_session": {}, "by_odds_band": {}, "by_month": {}}
for k, t in enumerate(TAUS):
    b = bets_at(k)
    res["main"][t] = stats(b)
    res["common_races_ref"][t] = stats(bets_at(k, common))
    res["by_jcd"][t] = {str(j): {kk: s[kk] for kk in ("bets", "roi", "clv_mean", "clv_win_rate")} for j, x in b.groupby("jcd") for s in [stats(x)]}
    res["by_session"][t] = {s_: stats(x) for s_, x in b.groupby("sess")}
    band = pd.cut(b.o, [0, 30, 100.0000001, np.inf], right=False, labels=["<30", "30-100", ">100"])
    res["by_odds_band"][t] = {str(s_): stats(x) for s_, x in b.groupby(band, observed=True)}
    res["by_month"][t] = {m: {kk: s[kk] for kk in ("bets", "roi", "ci95", "clv_mean", "clv_win_rate")} for m, x in b.groupby("mon") for s in [stats(x)]}
(D / "clv_result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
print(json.dumps({k: res[k] for k in ("period", "races_ok", "board_coverage", "board_lead_sec_median", "main")}, ensure_ascii=False, indent=1))
