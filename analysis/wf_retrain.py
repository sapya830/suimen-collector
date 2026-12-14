"""1着確率モデル(pre/post)の学び直し検証。2026-12-10。本番モデルは触らない。
使い方: python3 -u analysis/wf_retrain.py pre   (post は wf_post_retrain.py と同じ手順。pre は2024-01から学習)

背景: 現行 ml/models/model_post.txt(2026-07-17学習)は補正(isotonic)が119Rで学習され28段しかなく、
      postでは41%のレースで3艇以上のAI確率が同値になる。展示つきレースは現在約5.1万R。

手順:
  1) 2026-01-01〜2026-12-09 の post 特徴量を月ごとに作り analysis/wf/post_retrain/feat_YYYY-MM.parquet に保存
  2) 学習 1〜8月 / 補正(isotonic) 9月 / 検証 10/1〜12/9（時系列で分離）
  3) 検証期間で比較: 現行モデル / 新モデル(補正なし) / 新モデル(isotonic)
     指標: 勝者logloss(レース内正規化) / Brier / 本命1着率 / 3艇以上同値の割合
     市場: 締切60秒前の3連単オッズから逆算した1着確率の勝者logloss
     回収: 60秒前オッズで 確率×オッズ≥1.2・確率≥2%・オッズ<30 の3連単を各100円（/m の期待値買い既定）
候補モデルは analysis/wf/post_retrain/model/ に保存（本番の ml/models は変更しない）。
"""
from __future__ import annotations

import gc
import json
import pickle
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from collector.db import connect  # noqa: E402
from ml.features import build_features, feature_columns  # noqa: E402
from ml.trifecta import trifecta_probs  # noqa: E402

STAGE = sys.argv[1] if len(sys.argv) > 1 else "post"
OUT = ROOT / "analysis" / "wf" / f"{STAGE}_retrain"
OUT.mkdir(parents=True, exist_ok=True)
YEARS = [2024, 2025, 2026] if STAGE == "pre" else [2026]
MONTHS = [f"{y}-{m:02d}" for y in YEARS for m in range(1, 13)]
END = "2026-12-09"


def log(*a):
    print(datetime.now().strftime("%H:%M:%S"), *a, flush=True)


def build_month(conn, ym):
    fp = OUT / f"feat_{ym}_mb.parquet"  # _mb: 列ずれ行を欠損扱いにした版（古いキャッシュを使わない）
    if fp.exists():
        return
    ids = [r[0] for r in conn.execute(
        "SELECT id FROM race WHERE substr(race_date,1,7)=? AND race_date<=?", (ym, END))]
    parts = []
    for i in range(0, len(ids), 3000):
        df = build_features(conn, stage=STAGE, require_result=True, only_full6=True,
                            require_before=(STAGE == "post"), race_ids=ids[i:i + 3000],
                            mask_broken_boat=True)  # 2026-12-14 承認: 出走表の列ずれ行を欠損扱い
        if not df.empty:
            parts.append(df)
    if parts:
        df = pd.concat(parts, ignore_index=True)
        for c in df.columns:  # parquet 用に object の混在列を文字列化
            if df[c].dtype == object:
                df[c] = df[c].astype("string")
        df.to_parquet(fp)
        log(ym, "races", df["race_id"].nunique())
    else:
        log(ym, "no data")


def load(months):
    fs = [OUT / f"feat_{m}_mb.parquet" for m in months if (OUT / f"feat_{m}_mb.parquet").exists()]
    parts = []
    for f in fs:  # メモリ節約: 月ごとに float64→float32、文字列列は落とす
        d = pd.read_parquet(f)
        keep = [c for c in d.columns if pd.api.types.is_numeric_dtype(d[c]) or c == "race_date"]
        d = d[keep]
        for c in d.columns:
            if d[c].dtype == "float64":
                d[c] = d[c].astype("float32")
        parts.append(d)
    return pd.concat(parts, ignore_index=True)


def norm(df, p):
    s = pd.Series(np.clip(p, 1e-9, None), index=df.index)
    return (s / s.groupby(df["race_id"]).transform("sum")).to_numpy()


def metrics(df, p):
    pn = norm(df, p)
    y = df["is_win"].to_numpy()
    d = df[["race_id"]].assign(p=pn, y=y)
    ll = -np.log(np.clip(d.loc[d.y == 1, "p"], 1e-9, None)).mean()
    brier = ((d.p - d.y) ** 2).mean()
    top = d.loc[d.groupby("race_id")["p"].idxmax()]
    tie3 = d.groupby("race_id")["p"].apply(lambda s: s.round(6).value_counts().max() >= 3).mean()
    return {"winner_logloss": round(float(ll), 4), "brier": round(float(brier), 5),
            "top1_hit": round(float(top.y.mean()), 4), "tie3_rate": round(float(tie3), 4),
            "n_races": int(d.race_id.nunique())}, pn


def board60(conn, rid):
    r = conn.execute("SELECT race_date, close_at FROM race WHERE id=?", (rid,)).fetchone()
    if not r or not r[1]:
        return None
    lim = (datetime.strptime(f"{r[0]} {r[1]}", "%Y-%m-%d %H:%M") - timedelta(hours=9, seconds=60)).strftime("%Y-%m-%dT%H:%M:%S")
    t = conn.execute("SELECT MAX(fetched_at) FROM odds_ts WHERE race_id=? AND bet_type='3t' AND substr(fetched_at,1,19)<=?",
                     (rid, lim)).fetchone()[0]
    if not t:
        return None
    return {c: float(o) for c, o in conn.execute(
        "SELECT combo, odds FROM odds_ts WHERE race_id=? AND bet_type='3t' AND fetched_at=? AND odds IS NOT NULL", (rid, t))}


def main():
    conn = connect()
    for ym in MONTHS:
        build_month(conn, ym)
        gc.collect()

    import lightgbm as lgb
    from sklearn.isotonic import IsotonicRegression

    tr = load([m for m in MONTHS if m < "2026-09"]); ca = load(["2026-09"]); te = load(["2026-10", "2026-11", "2026-12"])
    feats = [f for f in feature_columns(tr) if f in ca.columns and f in te.columns and pd.api.types.is_numeric_dtype(tr[f])]
    log("train", tr.race_id.nunique(), "calib", ca.race_id.nunique(), "test", te.race_id.nunique(), "feats", len(feats))
    params = dict(objective="binary", metric="binary_logloss", num_leaves=63, learning_rate=0.03,
                  feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, min_data_in_leaf=100, verbose=-1)
    # early stopping は 8月を内部検証に使う（9月の補正・10月以降の検証には触れない）
    inner_va = tr["race_date"].astype(str) >= "2026-08-01"
    dtr = lgb.Dataset(tr.loc[~inner_va, feats].astype("float32"), label=tr.loc[~inner_va, "is_win"])
    dva = lgb.Dataset(tr.loc[inner_va, feats].astype("float32"), label=tr.loc[inner_va, "is_win"], reference=dtr)
    m = lgb.train(params, dtr, 3000, valid_sets=[dva], callbacks=[lgb.early_stopping(100), lgb.log_evaluation(200)])
    best = m.best_iteration
    # 全1〜8月で best_iteration 回で学び直す
    m = lgb.train(params, lgb.Dataset(tr[feats].astype("float32"), label=tr["is_win"]), best)
    iso = IsotonicRegression(out_of_bounds="clip").fit(m.predict(ca[feats].astype("float32")), ca["is_win"])
    md = OUT / "model"; md.mkdir(exist_ok=True)
    m.save_model(str(md / f"model_{STAGE}.txt"))
    (md / f"calibrator_{STAGE}.pkl").write_bytes(pickle.dumps(iso))
    (md / f"features_{STAGE}.json").write_text(json.dumps({"features": feats, "params": params, "best_iteration": best},
                                                      ensure_ascii=False, indent=2), encoding="utf-8")
    log("new model saved; iso steps", len(iso.X_thresholds_))
    del tr, dtr, dva; gc.collect()

    # 現行モデル
    cur = __import__("lightgbm").Booster(model_file=str(ROOT / f"ml/models/model_{STAGE}.txt"))
    cur_iso = pickle.loads((ROOT / f"ml/models/calibrator_{STAGE}.pkl").read_bytes())
    cur_feats = json.loads((ROOT / f"ml/models/features_{STAGE}.json").read_text(encoding="utf-8"))["features"]
    X = te.copy()
    for f in cur_feats:
        if f not in X.columns:
            X[f] = np.nan
    variants = {
        "current_iso": cur_iso.predict(cur.predict(X[cur_feats].astype("float32"))),
        "current_raw": cur.predict(X[cur_feats].astype("float32")),
        "new_raw": m.predict(te[feats].astype("float32")),
    }
    variants["new_iso"] = iso.predict(variants["new_raw"])
    res, P = {}, {}
    for k, p in variants.items():
        res[k], P[k] = metrics(te, p)
        log(k, res[k])

    # 市場(60秒前オッズ逆算)と回収率
    rids = te["race_id"].unique()
    pay = {r: (c, a) for r, c, a in conn.execute(
        f"SELECT race_id, combo, amount FROM payout WHERE bet_type='3t' AND race_id IN ({','.join(map(str, rids))})")}
    lanes = te[["race_id", "lane"]].to_numpy()
    roi = {k: {"bets": 0, "stake": 0, "ret": 0, "hits": 0, "cum": [], "races": 0} for k in variants}
    mk_ll, mk_n = [], 0
    win_lane = te.loc[te.is_win == 1].set_index("race_id")["lane"].to_dict()
    pos = te.groupby("race_id").indices
    lane_arr = te["lane"].to_numpy()
    for j, rid in enumerate(rids):
        b = board60(conn, int(rid))
        if not b or len(b) < 100:
            continue
        mk_n += 1
        # 市場の1着確率: 1/オッズを正規化して艇ごとに周辺化
        inv = {c: 1 / o for c, o in b.items() if o > 0}
        s = sum(inv.values())
        w = np.zeros(6)
        for c, v in inv.items():
            w[int(c[0]) - 1] += v / s
        wl = win_lane.get(rid)
        if wl:
            mk_ll.append(-np.log(max(w[wl - 1], 1e-9)))
        pc, ac = pay.get(rid, (None, None))
        idx = pos[rid]
        for k in variants:
            p6 = P[k][idx][np.argsort(lane_arr[idx])]
            combos, tri = trifecta_probs(p6)
            got = 0
            for c, pr in zip(combos, tri):
                o = b.get(c)
                if o and pr >= 0.02 and o < 30 and pr * o >= 1.2:
                    roi[k]["bets"] += 1; roi[k]["stake"] += 100
                    r_ = (ac or 0) if c == pc else 0
                    roi[k]["ret"] += r_; roi[k]["hits"] += 1 if r_ else 0
                    got += r_ - 100
            if got:
                roi[k]["cum"].append(got)
        if j % 2000 == 0:
            log("roi progress", j, len(rids))
    for k, r in roi.items():
        cum = np.cumsum(r.pop("cum")) if r["bets"] else np.array([0])
        r["roi"] = round(r["ret"] / r["stake"], 4) if r["stake"] else None
        r["hit_rate"] = round(r["hits"] / r["bets"], 4) if r["bets"] else None
        r["max_dd"] = int((np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]).max())
        r.pop("races")
    out = {"stage": STAGE, "period": {"train": f"{MONTHS[0]}..2026-08", "calib": "2026-09", "test": f"2026-10-01..{END}"},
           "metrics": res, "market60": {"winner_logloss": round(float(np.mean(mk_ll)), 4) if mk_ll else None, "n_races": mk_n},
           "ev_rule": "60秒前オッズ, 確率>=2%, オッズ<30, 確率×オッズ>=1.2, 各100円", "roi": roi,
           "new_iso_steps": int(len(iso.X_thresholds_)), "current_iso_steps": int(len(cur_iso.X_thresholds_))}
    (OUT / "result.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    log("DONE", json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
