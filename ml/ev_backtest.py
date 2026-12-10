"""EV選別戦略のバックテスト（全板オッズ odds_ts が揃うレースのみ）。

各レースで: モデル1着確率 → Plackett-Luceで3連単確率 → 締切直近オッズ板と突合 →
EV>閾値の目を選別 → フラクショナルKellyで配分 → 実結果(payout)で損益を集計。
ROI に レース単位ブートストラップの95%信頼区間を付ける。

--sweep でEV閾値(1.0,1.05,...)を一括比較し、ROIが1.0を超える最適閾値を探せる
（オッズ板の取得は1回だけ、閾値はメモリ内で振るので高速）。

制約: odds_ts は過去バックフィルに含まれないため、対象は「リアルタイム収集で
オッズ板が保存されたレース」に限られる。件数が少ないうちは参考値（CIで判断）。
同じ ml.ev のロジックがライブ推論（締切前に実オッズを引く本番配分）でもそのまま動く。

使い方:
  python -m ml.ev_backtest --stage pre                          # 単一閾値
  python -m ml.ev_backtest --stage pre --sweep                  # 閾値スイープ
  python -m ml.ev_backtest --stage pre --sweep --kelly 0.5      # Kelly安全率変更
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
from ml.trifecta import trifecta_probs
from ml.ev import select_ev_bets, kelly_stakes, latest_odds_board
from ml.backtest import _bootstrap_ci, _load_payouts

SWEEP_THRESHOLDS = [1.0, 1.05, 1.1, 1.15, 1.2, 1.3, 1.5, 2.0]


def _prepare(args):
    """モデル適用→オッズ板取得まで（閾値に依らない前処理）。
    戻り値: races = list[(prob_map, odds, win_combo, amount)]。"""
    import lightgbm as lgb

    feat_path = args.features or f"ml/features_{args.stage}.parquet"
    fp = Path(feat_path)
    df = (pd.read_parquet(fp) if fp.suffix == ".parquet"
          else pd.read_csv(fp)).reset_index(drop=True)
    feats = feature_columns(df)

    mdl = Path(args.models)
    model = lgb.Booster(model_file=str(mdl / f"model_{args.stage}.txt"))
    iso = pickle.loads((mdl / f"calibrator_{args.stage}.pkl").read_bytes())

    if args.all_test:
        dfte = df
    else:
        _, _, te = time_split(df, args.valid_frac, args.test_frac)
        dfte = df.loc[te].reset_index(drop=True)

    p_raw = model.predict(dfte[feats])
    p_cal = iso.predict(p_raw)
    s = pd.Series(p_cal, index=dfte.index)
    tot = s.groupby(dfte["race_id"]).transform("sum").replace(0, np.nan)
    dfte = dfte.assign(p_norm=(s / tot).fillna(1 / 6).to_numpy())

    conn = connect()
    race_ids = [int(r) for r, sub in dfte.groupby("race_id") if len(sub) == 6]
    payouts = _load_payouts(conn, race_ids)

    races = []
    for rid, sub in dfte.groupby("race_id"):
        rid = int(rid)
        if len(sub) != 6 or rid not in payouts:
            continue
        odds = latest_odds_board(conn, rid)
        if not odds:
            continue
        p = sub.sort_values("lane")["p_norm"].to_numpy()
        combos, probs = trifecta_probs(p)
        races.append((dict(zip(combos, probs)), odds, *payouts[rid]))
    conn.close()
    return races


def _simulate_ev(races, ev_threshold, max_points, kelly, bankroll, budget, bootstrap):
    costs, rets = [], []
    n_bet = total_points = 0
    for prob_map, odds, win_combo, amount in races:
        bets = select_ev_bets(prob_map, odds, ev_threshold, max_points)
        bets = kelly_stakes(bets, bankroll, kelly, budget)
        if not bets:
            continue
        n_bet += 1
        total_points += len(bets)
        stake = sum(b.stake for b in bets)
        won = next((b for b in bets if b.combo == win_combo), None)
        ret = won.stake / 100 * amount if won else 0
        costs.append(stake)
        rets.append(ret)
    costs = np.asarray(costs, float)
    rets = np.asarray(rets, float)
    bet_sum = float(costs.sum())
    ret_sum = float(rets.sum())
    roi = ret_sum / bet_sum if bet_sum else 0.0
    lo, hi = _bootstrap_ci(costs, rets, bootstrap) if len(costs) else (0.0, 0.0)
    return {"ev_threshold": ev_threshold, "races_bet": n_bet,
            "avg_points": round(total_points / n_bet, 2) if n_bet else 0,
            "bets_yen": int(bet_sum), "returns_yen": int(ret_sum),
            "roi": round(roi, 4), "roi_ci95": [lo, hi], "profitable_95": lo > 1.0}


def main() -> None:
    ap = argparse.ArgumentParser(description="EV選別バックテスト")
    ap.add_argument("--stage", choices=["pre", "post"], default="pre")
    ap.add_argument("--features", default=None)
    ap.add_argument("--models", default="ml/models")
    ap.add_argument("--valid-frac", type=float, default=0.15)
    ap.add_argument("--test-frac", type=float, default=0.15)
    ap.add_argument("--ev", type=float, default=1.0, help="EV閾値(単一実行時)")
    ap.add_argument("--sweep", action="store_true", help="EV閾値を一括比較")
    ap.add_argument("--max-points", type=int, default=None)
    ap.add_argument("--kelly", type=float, default=0.25)
    ap.add_argument("--bankroll", type=float, default=100000)
    ap.add_argument("--budget", type=float, default=None)
    ap.add_argument("--all-test", action="store_true",
                    help="test期間に限らずオッズ板のある全レースを対象")
    ap.add_argument("--bootstrap", type=int, default=2000)
    ap.add_argument("--out", default="ml/models")
    args = ap.parse_args()

    races = _prepare(args)
    print(f"[{args.stage}] オッズ板のあるレース: {len(races)}")
    if not races:
        print("\n⚠ オッズ板(odds_ts)のあるレースが0件。リアルタイム収集(scheduler)で"
              "オッズを蓄積してから再実行してください（過去バックフィルには含まれない）。")
        return

    if args.sweep:
        rows = [_simulate_ev(races, t, args.max_points, args.kelly,
                             args.bankroll, args.budget, args.bootstrap)
                for t in SWEEP_THRESHOLDS]
        print(f"\n=== EV閾値スイープ（Kelly={args.kelly}） ===")
        print(f"{'EV>':>5} {'買レース':>7} {'平均点':>6} {'roi':>8}   95%CI            黒字?")
        for r in rows:
            ci = r["roi_ci95"]
            flag = "★" if r["profitable_95"] else ""
            print(f"{r['ev_threshold']:>5} {r['races_bet']:>7} {r['avg_points']:>6} "
                  f"{r['roi']:>8.4f}   [{ci[0]:>6}, {ci[1]:>7}]  {flag}")
        result = {"stage": args.stage, "kelly_frac": args.kelly,
                  "races_with_odds": len(races), "sweep": rows}
    else:
        r = _simulate_ev(races, args.ev, args.max_points, args.kelly,
                         args.bankroll, args.budget, args.bootstrap)
        r.update({"stage": args.stage, "kelly_frac": args.kelly,
                  "races_with_odds": len(races)})
        print(json.dumps(r, ensure_ascii=False, indent=2))
        result = r

    outp = Path(args.out) / f"ev_backtest_{args.stage}.json"
    outp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n保存: {outp}")


if __name__ == "__main__":
    main()
