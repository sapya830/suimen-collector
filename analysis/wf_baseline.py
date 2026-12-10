"""Step1: 現行preモデルのウォークフォワード基準値（2026-06〜）。
月ごとに「その月より前」で学習→その月を予測。3連単は締切60秒前のオッズ板で EV>t を各100円買い。
出力: analysis/wf/baseline.json, baseline_bets.parquet, wf_preds.parquet
"""
import json, sqlite3, sys, time
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np, pandas as pd
import lightgbm as lgb
from sklearn.isotonic import IsotonicRegression
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ml.features import build_features, feature_columns
from ml.trifecta import trifecta_matrix, COMBOS

OUT = Path("analysis/wf"); OUT.mkdir(parents=True, exist_ok=True)
T0 = time.time()
def log(*a): print(f"[{time.time()-T0:7.0f}s]", *a, flush=True)

conn = sqlite3.connect("file:suimen.db?mode=ro", uri=True)
fp = OUT / "features_pre_all.parquet"
if fp.exists():
    df = pd.read_parquet(fp)
else:
    df = build_features(conn, stage="pre"); df.to_parquet(fp)
log("features", df.shape, df.race_date.min(), df.race_date.max())
feats = feature_columns(df)
MONTHS = ["2026-06","2026-07","2026-08","2026-09","2026-10","2026-11","2026-12"]
params = dict(objective="binary", metric="binary_logloss", num_leaves=63, learning_rate=0.05,
              feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, min_data_in_leaf=100, verbose=-1)
preds = []
for m in MONTHS:
    start = m + "-01"
    nxt = (datetime.strptime(start, "%Y-%m-%d") + timedelta(days=32)).strftime("%Y-%m-01")
    hist = df[df.race_date < start]; te = df[(df.race_date >= start) & (df.race_date < nxt)]
    if te.empty: continue
    ids = hist[["race_id","race_date"]].drop_duplicates().sort_values(["race_date","race_id"]).race_id.to_numpy()
    cut = int(len(ids)*0.9); va_ids = set(ids[cut:])
    va = hist.race_id.isin(va_ids); tr = ~va
    dtr = lgb.Dataset(hist.loc[tr, feats], label=hist.loc[tr, "is_win"])
    dva = lgb.Dataset(hist.loc[va, feats], label=hist.loc[va, "is_win"], reference=dtr)
    mdl = lgb.train(params, dtr, 3000, valid_sets=[dva], callbacks=[lgb.early_stopping(100, verbose=False)])
    iso = IsotonicRegression(out_of_bounds="clip").fit(mdl.predict(hist.loc[va, feats], num_iteration=mdl.best_iteration), hist.loc[va, "is_win"])
    p = iso.predict(mdl.predict(te[feats], num_iteration=mdl.best_iteration))
    t = te[["race_id","race_date","jcd","race_no","lane","is_win"]].copy(); t["p"] = p
    t["p"] = t.p / t.groupby("race_id").p.transform("sum")
    preds.append(t); log(m, "trained iter", mdl.best_iteration, "test races", t.race_id.nunique())
P = pd.concat(preds); P.to_parquet(OUT / "wf_preds.parquet")

# --- odds boards ---
race = pd.read_sql_query("select id race_id, race_date, close_at from race where race_date>='2026-06-01'", conn)
race = race[race.race_id.isin(P.race_id.unique())]
pay = pd.read_sql_query("select race_id, combo, amount from payout where bet_type='3t' and race_id in (select id from race where race_date>='2026-06-01')", conn)
pay = pay.dropna().drop_duplicates("race_id").set_index("race_id")
cidx = {c: i for i, c in enumerate(COMBOS)}
rows = []
for k, r in enumerate(race.itertuples()):
    if r.race_id not in pay.index or not r.close_at: continue
    ts = [x[0] for x in conn.execute("select distinct fetched_at from odds_ts where race_id=? and bet_type='3t' order by fetched_at", (r.race_id,))]
    if not ts: continue
    close_utc = datetime.strptime(f"{r.race_date} {r.close_at}", "%Y-%m-%d %H:%M") - timedelta(hours=9)
    lim = (close_utc - timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%S")
    pre = [t for t in ts if t[:19] <= lim]
    if not pre: continue
    def board(t):
        o = np.full(120, np.nan)
        for c, v in conn.execute("select combo, odds from odds_ts where race_id=? and bet_type='3t' and fetched_at=?", (r.race_id, t)):
            if c in cidx and v: o[cidx[c]] = v
        return o
    rows.append((r.race_id, r.race_date, board(pre[-1]), board(ts[-1]), pay.loc[r.race_id, "combo"], pay.loc[r.race_id, "amount"]))
    if k % 3000 == 0: log("odds", k, len(rows))
log("races with pre-close board", len(rows))
rid = np.array([x[0] for x in rows]); dates = np.array([x[1] for x in rows])
O60 = np.stack([x[2] for x in rows]); OF = np.stack([x[3] for x in rows])
win = np.array([cidx.get(x[4], -1) for x in rows]); amt = np.array([x[5] for x in rows], float)
np.savez_compressed(OUT / "boards.npz", rid=rid, dates=dates, O60=O60, OF=OF, win=win, amt=amt)

Pw = P.pivot(index="race_id", columns="lane", values="p").reindex(rid)
M = trifecta_matrix(Pw.to_numpy())
ok = (win >= 0) & ~np.isnan(Pw.to_numpy()).any(1)
def mkt(O):
    q = np.where(np.isnan(O), 0, 1/O); return q / q.sum(1, keepdims=True)
res = {"n_races": int(ok.sum()), "period": [str(dates[ok].min()), str(dates[ok].max())]}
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
