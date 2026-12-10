"""Step1 評価部（boards.npz と wf_preds.parquet から）"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ml.trifecta import trifecta_matrix, COMBOS
OUT = Path("analysis/wf")
P = pd.read_parquet(OUT / "wf_preds.parquet")
z = np.load(OUT / "boards.npz", allow_pickle=True)
rid, dates, O60, OF, win, amt = z["rid"], z["dates"].astype(str), z["O60"], z["OF"], z["win"], z["amt"]
def log(*a): print(*a, flush=True)
Pw = P.pivot(index="race_id", columns="lane", values="p").reindex(rid)
M = trifecta_matrix(Pw.to_numpy())
ok = (win >= 0) & ~np.isnan(Pw.to_numpy()).any(1)
def mkt(O):
    q = np.where(np.isnan(O), 0, 1/O); return q / q.sum(1, keepdims=True)
res = {"n_races": int(ok.sum()), "period": [str(sorted(dates[ok])[0]), str(sorted(dates[ok])[-1])]}
ii = np.where(ok)[0]
for name, Q in [("model", M), ("market_60s", mkt(O60)), ("market_final", mkt(OF))]:
    res[f"logloss_winner_{name}"] = float(-np.log(np.clip(Q[ii, win[ii]], 1e-9, 1)).mean())

def sim(O, t, Pm=M):
    ev = Pm * O
    sel = (ev > t) & ~np.isnan(O) & ok[:, None]
    nb = sel.sum(1); hit = sel[np.arange(len(win)), np.where(win >= 0, win, 0)] & (win >= 0)
    stake = nb * 100.0; ret = np.where(hit, amt, 0.0)
    m = nb > 0
    order = np.argsort(dates[m], kind="stable")
    pnl = (ret - stake)[m][order]; cum = np.cumsum(pnl)
    mdd = float((np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]).max())
    rng = np.random.default_rng(0); S, R = stake[m], ret[m]
    bs = [R[j].sum()/S[j].sum() for j in (rng.integers(0, m.sum(), m.sum()) for _ in range(1000))]
    bym = pd.DataFrame({"mon": pd.Series(dates[m]).str[:7], "s": S, "r": R}).groupby("mon").sum()
    return {"ev_t": t, "races_bet": int(m.sum()), "bets": int(nb.sum()), "stake": int(S.sum()), "ret": int(R.sum()),
            "roi": round(R.sum()/S.sum(), 4), "ci95": [round(np.percentile(bs, 2.5), 3), round(np.percentile(bs, 97.5), 3)],
            "hit_rate_race": round(float(hit[m].mean()), 4), "max_drawdown_yen": int(mdd),
            "roi_by_month": {k: round(v.r/v.s, 3) for k, v in bym.iterrows()}}
res["ev_60s"] = [sim(O60, t) for t in [1.0, 1.1, 1.2, 1.3, 1.5, 2.0, 3.0]]
res["ev_final_ref"] = [sim(OF, t) for t in [1.0, 1.2, 1.5, 2.0]]
allbuy = (~np.isnan(O60) & ok[:, None]).sum(1)
res["buy_all_120_roi"] = round(float(amt[ok].sum() / (allbuy[ok].sum()*100)), 4)
(OUT / "baseline.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
log("DONE"); print(json.dumps(res, ensure_ascii=False, indent=1))
