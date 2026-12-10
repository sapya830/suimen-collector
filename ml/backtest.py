"""学習済み1着確率モデルで3連単フラットベット回収率をバックテストする。

やること
========
- train.py と同じ時系列分割を再現し、**test期間のレースだけ**を評価対象にする
  （学習データでのバックテストはリークになるため）。
- 各レースで 1着確率 → Plackett-Luce → 120通りの3連単確率。
- 戦略ごとに「買い目に均等100円ベット、的中なら payout の実払戻、外れは0」で
  回収率(ROI)・的中率・平均払戻を集計。全体 / N別 / 会場別に出す。

回収率の定義（過去バックテスト）:
    ROI = Σ(的中時の払戻) / Σ(賭け金)
  外れ目の払戻は0なので全板オッズは不要。payout(bet_type='3t') の当選払戻だけで足りる。
  ※事前EV（オッズ×確率で妙味選別）は全板オッズが要るため別途 odds_ts 蓄積後に対応。

戦略:
  model_topN … モデル3連単確率の上位N点を買う（N=1,2,3,6,12,18,24）
  honmei_form … 1号艇1着固定フォーメーション 1-*-* の20点（ベースライン比較）

使い方:
  python -m ml.backtest --stage pre
  python -m ml.backtest --stage pre --n 6      # 会場別を出すときの点数
"""
from __future__ import annotations

import argparse
import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

from collector.db import connect
from ml.features import feature_columns
from ml.train import time_split
from ml.trifecta import trifecta_matrix, COMBOS

_HONMEI = [c for c in COMBOS if c.startswith("1-")]  # 1着1号艇固定の20点


def _load_payouts(conn, race_ids) -> dict[int, tuple[str, int]]:
    """race_id -> (winning 3連単combo, amount)。payout が無い/不成立は除外。"""
    if not race_ids:
        return {}
    q = ("SELECT race_id, combo, amount FROM payout "
         "WHERE bet_type='3t' AND amount IS NOT NULL AND combo IS NOT NULL")
    out = {}
    for rid, combo, amount in conn.execute(q):
        out[int(rid)] = (combo, int(amount))
    ids = set(int(x) for x in race_ids)
    return {k: v for k, v in out.items() if k in ids}


def _race_probs(df_test: pd.DataFrame, p_norm: np.ndarray):
    """test の (race_id, lane, p) から race_id -> (combos, tri_probs) を作る。"""
    tmp = df_test[["race_id", "lane"]].copy()
    tmp["p"] = p_norm
    race_ids, P = [], []
    for rid, sub in tmp.groupby("race_id"):
        if len(sub) != 6:
            continue
        vec = sub.sort_values("lane")["p"].to_numpy()
        race_ids.append(int(rid))
        P.append(vec)
    if not race_ids:
        return [], np.empty((0, 120))
    return race_ids, trifecta_matrix(np.vstack(P))


def _bootstrap_ci(costs: np.ndarray, rets: np.ndarray, b: int = 2000,
                  seed: int = 0) -> tuple[float, float]:
    """レース単位リサンプリングで ROI の95%信頼区間を返す。"""
    n = len(costs)
    if n == 0:
        return (0.0, 0.0)
    rng = np.random.default_rng(seed)
    rois = np.empty(b)
    for k in range(b):
        idx = rng.integers(0, n, n)
        c = costs[idx].sum()
        rois[k] = rets[idx].sum() / c if c else 0.0
    lo, hi = np.percentile(rois, [2.5, 97.5])
    return round(float(lo), 4), round(float(hi), 4)


def _simulate(race_ids, tri, payouts, combo_index, pick_fn, bootstrap: int = 0) -> dict:
    """pick_fn(row_probs)->買う列indexの配列。ROI等（任意でCI）を返す。"""
    costs, rets = [], []
    hits = 0
    for i, rid in enumerate(race_ids):
        if rid not in payouts:
            continue
        win_combo, amount = payouts[rid]
        picks = pick_fn(tri[i])
        costs.append(100 * len(picks))
        wi = combo_index.get(win_combo)
        if wi is not None and wi in picks:
            rets.append(amount)
            hits += 1
        else:
            rets.append(0)
    costs = np.asarray(costs, float)
    rets = np.asarray(rets, float)
    n_races = len(costs)
    bet = float(costs.sum())
    ret = float(rets.sum())
    out = {"races": n_races, "bets_yen": int(bet), "returns_yen": int(ret),
           "roi": round(ret / bet, 4) if bet else 0.0,
           "hit_rate": round(hits / n_races, 4) if n_races else 0.0, "hits": hits}
    if bootstrap:
        lo, hi = _bootstrap_ci(costs, rets, bootstrap)
        out["roi_ci95"] = [lo, hi]
        out["profitable_95"] = lo > 1.0   # 下限が1超なら統計的に黒字
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="3連単フラットベット回収率バックテスト")
    ap.add_argument("--stage", choices=["pre", "post"], default="pre")
    ap.add_argument("--features", default=None)
    ap.add_argument("--models", default="ml/models")
    ap.add_argument("--valid-frac", type=float, default=0.15)
    ap.add_argument("--test-frac", type=float, default=0.15)
    ap.add_argument("--n", type=int, default=6, help="会場別集計で買う点数")
    ap.add_argument("--bootstrap", type=int, default=2000,
                    help="ROIの95%%信頼区間のブートストラップ回数(0で無効)")
    ap.add_argument("--out", default="ml/models")
    args = ap.parse_args()

    import lightgbm as lgb

    feat_path = args.features or f"ml/features_{args.stage}.parquet"
    fp = Path(feat_path)
    df = (pd.read_parquet(fp) if fp.suffix == ".parquet"
          else pd.read_csv(fp)).reset_index(drop=True)
    feats = feature_columns(df)

    mdl = Path(args.models)
    model = lgb.Booster(model_file=str(mdl / f"model_{args.stage}.txt"))
    iso = pickle.loads((mdl / f"calibrator_{args.stage}.pkl").read_bytes())

    _, _, te = time_split(df, args.valid_frac, args.test_frac)
    dfte = df.loc[te].reset_index(drop=True)

    p_raw = model.predict(dfte[feats])
    p_cal = iso.predict(p_raw)
    # レース内正規化（1着確率として）
    s = pd.Series(p_cal, index=dfte.index)
    tot = s.groupby(dfte["race_id"]).transform("sum").replace(0, np.nan)
    p_norm = (s / tot).fillna(1 / 6).to_numpy()

    race_ids, tri = _race_probs(dfte, p_norm)
    combo_index = {c: i for i, c in enumerate(COMBOS)}
    conn = connect()
    payouts = _load_payouts(conn, race_ids)
    conn.close()
    print(f"[{args.stage}] test races={len(race_ids)} "
          f"payout有り={len(payouts)}")

    # --- N別（モデル上位N点） ---
    def topn_fn(n):
        return lambda probs: np.argsort(probs)[::-1][:n]

    results = {"stage": args.stage, "test_races": len(race_ids),
               "payout_races": len(payouts), "by_n": {}, "by_venue": {}}
    print("\n=== モデル上位N点 フラットベット（roi [95%CI]） ===")
    print(f"{'N':>4} {'races':>7} {'hit_rate':>9} {'roi':>8}   95%CI")
    for n in (1, 2, 3, 6, 12, 18, 24):
        r = _simulate(race_ids, tri, payouts, combo_index, topn_fn(n), args.bootstrap)
        results["by_n"][n] = r
        ci = r.get("roi_ci95", ["-", "-"])
        print(f"{n:>4} {r['races']:>7} {r['hit_rate']:>9.4f} {r['roi']:>8.4f}   "
              f"[{ci[0]}, {ci[1]}]")

    # ベースライン：1号艇1着固定20点
    honmei_idx = np.array([combo_index[c] for c in _HONMEI])
    rb = _simulate(race_ids, tri, payouts, combo_index,
                   lambda probs: honmei_idx, args.bootstrap)
    results["honmei_form20"] = rb
    print(f"\n[baseline] 1号艇1着固定20点: races={rb['races']} "
          f"hit_rate={rb['hit_rate']} roi={rb['roi']} "
          f"CI={rb.get('roi_ci95')}")

    # --- 会場別（N点固定） ---
    jcd_of = (dfte.drop_duplicates("race_id").set_index("race_id")["jcd"].to_dict())
    by_v: dict[int, list[int]] = {}
    for idx, rid in enumerate(race_ids):
        by_v.setdefault(int(jcd_of.get(rid, 0)), []).append(idx)
    print(f"\n=== 会場別 回収率（モデル上位{args.n}点, roi [95%CI]） ===")
    print(f"{'jcd':>4} {'races':>7} {'hit_rate':>9} {'roi':>8}   95%CI          黒字?")
    for jcd in sorted(by_v):
        ids = [race_ids[i] for i in by_v[jcd]]
        sub_tri = tri[by_v[jcd]]
        r = _simulate(ids, sub_tri, payouts, combo_index, topn_fn(args.n), args.bootstrap)
        results["by_venue"][jcd] = r
        if r["races"]:
            ci = r.get("roi_ci95", ["-", "-"])
            flag = "★" if r.get("profitable_95") else ""
            print(f"{jcd:>4} {r['races']:>7} {r['hit_rate']:>9.4f} {r['roi']:>8.4f}   "
                  f"[{ci[0]:>6}, {ci[1]:>7}]  {flag}")

    outp = Path(args.out) / f"backtest_{args.stage}.json"
    outp.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n保存: {outp}")


if __name__ == "__main__":
    main()
