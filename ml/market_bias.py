"""オッズ帯別ROI = 市場の人気-穴バイアス検証（高配当ゾーンの妙味の有無）。

パリミュチュエルでは早いオッズを固定できないため、狙えるのは「市場が系統的に
過小/過大評価しているオッズ帯」の構造的歪みだけ。これを最終払戻データで直接測る:

  各レースの3連単オッズ板(締切直近スナップショット)を取り、120通りを **オッズ帯** に分類。
  帯ごとに「その帯の全目に100円ずつ賭けたら」の回収率(ROI)を、全レースで集計する:
      ROI(帯) = Σ(的中時の払戻) / Σ(賭け金)
  外れ目は0円なので、払戻は当選目(payout)だけ分かれば足りる。

  ROI>1 の帯があれば、その高配当ゾーンに構造的な妙味(市場の過小評価)がある。
  高オッズ帯ほどROIが下がるなら「穴は過剰に買われている(人気-穴バイアス)」の証拠。

ROI はレース単位ブートストラップで95%信頼区間を付ける（★=下限>1で統計的に黒字）。

オプション --model-filter: 各帯で「モデル3連単確率が上位の目だけ」買う。市場の歪み×
  モデルの地力を掛けて、帯内で勝ち目を絞れるか（穴の中の本命）を見る。

使い方:
  python -m ml.market_bias                       # 全オッズ板レース・帯別ROI
  python -m ml.market_bias --model-filter --stage pre --top-frac 0.3
  python -m ml.market_bias --bet-type 3t --bootstrap 3000
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from collector.db import connect
from ml.backtest import _bootstrap_ci

# オッズ帯の境界（3連単向け）。必要なら --bands で上書き可。
DEFAULT_BANDS = [1, 5, 10, 20, 30, 50, 100, 200, 500, 1000, 100000]


def _odds_board(conn, race_id: int, bet_type: str) -> dict[str, float]:
    row = conn.execute(
        "SELECT MAX(fetched_at) FROM odds_ts WHERE race_id=? AND bet_type=?",
        (race_id, bet_type)).fetchone()
    if not row or row[0] is None:
        return {}
    latest = row[0]
    return {c: float(o) for c, o in conn.execute(
        "SELECT combo, odds FROM odds_ts WHERE race_id=? AND bet_type=? "
        "AND fetched_at=? AND odds IS NOT NULL", (race_id, bet_type, latest))}


def _payouts(conn, bet_type: str) -> dict[int, tuple[str, int]]:
    q = ("SELECT race_id, combo, amount FROM payout "
         "WHERE bet_type=? AND amount IS NOT NULL AND combo IS NOT NULL")
    return {int(r): (c, int(a)) for r, c, a in conn.execute(q, (bet_type,))}


def _band_index(odds: float, bands: list) -> int:
    for i in range(len(bands) - 1):
        if bands[i] <= odds < bands[i + 1]:
            return i
    return -1


def run(conn, bet_type="3t", bands=None, model_probs=None, top_frac=1.0,
        bootstrap=2000) -> dict:
    """model_probs: {race_id: {combo: p}} を渡すと帯内をモデル上位 top_frac に絞る。"""
    bands = bands or DEFAULT_BANDS
    nb = len(bands) - 1
    payouts = _payouts(conn, bet_type)
    # レース×帯の (cost, ret) を貯める（ブートストラップ用）
    race_ids = [rid for (rid,) in conn.execute(
        "SELECT DISTINCT race_id FROM odds_ts WHERE bet_type=?", (bet_type,))]
    cost = [[] for _ in range(nb)]
    ret = [[] for _ in range(nb)]
    wins = [0] * nb
    n_used = 0
    for rid in race_ids:
        if rid not in payouts:
            continue
        board = _odds_board(conn, rid, bet_type)
        if not board:
            continue
        wc, amt = payouts[rid]
        n_used += 1
        # 帯ごとの対象目
        buckets = [[] for _ in range(nb)]
        for combo, o in board.items():
            bi = _band_index(o, bands)
            if bi >= 0:
                buckets[bi].append(combo)
        for bi in range(nb):
            combos = buckets[bi]
            if model_probs and combos:            # 帯内をモデル上位に絞る
                pm = model_probs.get(rid, {})
                combos = sorted(combos, key=lambda c: pm.get(c, 0.0), reverse=True)
                k = max(1, int(round(len(combos) * top_frac)))
                combos = combos[:k]
            c = 100 * len(combos)
            r = amt if (combos and wc in combos) else 0
            cost[bi].append(c)
            ret[bi].append(r)
            if r > 0:
                wins[bi] += 1
    out = {"bet_type": bet_type, "races": n_used, "bands": []}
    for bi in range(nb):
        cc = np.asarray(cost[bi], float)
        rr = np.asarray(ret[bi], float)
        tot_c = float(cc.sum())
        tot_r = float(rr.sum())
        roi = tot_r / tot_c if tot_c else None
        lo, hi = _bootstrap_ci(cc, rr, bootstrap) if tot_c else (None, None)
        # その帯に賭けが発生したレース数と、賭けた延べ点数
        n_bet_races = int((cc > 0).sum())
        n_points = int(cc.sum() / 100)
        out["bands"].append({
            "range": f"{bands[bi]}-{bands[bi+1]}",
            "races": n_bet_races, "points": n_points, "hits": wins[bi],
            "roi": round(roi, 4) if roi is not None else None,
            "roi_ci95": [lo, hi],
            "profitable_95": (lo is not None and lo > 1.0),
        })
    return out


def _model_probs(stage, valid_frac, test_frac):
    """test期間の各レースの3連単確率 {race_id:{combo:p}} を作る（--model-filter用）。"""
    import pandas as pd, pickle, lightgbm as lgb
    from ml.features import feature_columns
    from ml.train import time_split
    from ml.trifecta import trifecta_probs, COMBOS
    fp = Path(f"ml/features_{stage}.parquet")
    df = pd.read_parquet(fp).reset_index(drop=True)
    feats = feature_columns(df)
    mdl = Path("ml/models")
    model = lgb.Booster(model_file=str(mdl / f"model_{stage}.txt"))
    iso = pickle.loads((mdl / f"calibrator_{stage}.pkl").read_bytes())
    _, _, te = time_split(df, valid_frac, test_frac)
    dfte = df.loc[te]
    p = iso.predict(model.predict(dfte[feats]))
    s = pd.Series(p, index=dfte.index)
    tot = s.groupby(dfte["race_id"]).transform("sum").replace(0, np.nan)
    dfte = dfte.assign(pn=(s / tot).fillna(1 / 6).to_numpy())
    out = {}
    for rid, sub in dfte.groupby("race_id"):
        if len(sub) != 6:
            continue
        combos, pr = trifecta_probs(sub.sort_values("lane")["pn"].to_numpy())
        out[int(rid)] = dict(zip(combos, pr))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="オッズ帯別ROI(人気-穴バイアス)検証")
    ap.add_argument("--bet-type", default="3t")
    ap.add_argument("--bands", help="カンマ区切りの境界(例 1,5,10,50,100,10000)")
    ap.add_argument("--model-filter", action="store_true", help="帯内をモデル上位に絞る")
    ap.add_argument("--stage", choices=["pre", "post"], default="pre")
    ap.add_argument("--top-frac", type=float, default=0.3)
    ap.add_argument("--valid-frac", type=float, default=0.15)
    ap.add_argument("--test-frac", type=float, default=0.15)
    ap.add_argument("--bootstrap", type=int, default=2000)
    ap.add_argument("--out", default="ml/models")
    args = ap.parse_args()

    bands = [float(x) for x in args.bands.split(",")] if args.bands else DEFAULT_BANDS
    mp = None
    if args.model_filter:
        mp = _model_probs(args.stage, args.valid_frac, args.test_frac)

    conn = connect()
    res = run(conn, args.bet_type, bands, mp, args.top_frac, args.bootstrap)
    conn.close()

    print(f"[{args.bet_type}] 対象レース: {res['races']}"
          + (f" / モデル上位{args.top_frac:.0%}に絞り" if mp else " / 帯内フラット全買い"))
    print(f"{'オッズ帯':>12} {'レース':>6} {'点数':>7} {'的中':>6} {'ROI':>7}   95%CI          黒字?")
    for b in res["bands"]:
        if not b["points"]:
            continue
        ci = b["roi_ci95"]
        cis = f"[{ci[0]}, {ci[1]}]" if ci[0] is not None else "-"
        flag = "★" if b["profitable_95"] else ""
        print(f"{b['range']:>12} {b['races']:>6} {b['points']:>7} {b['hits']:>6} "
              f"{b['roi']:>7} {cis:>18}  {flag}")
    outp = Path(args.out) / f"market_bias_{args.bet_type}.json"
    outp.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"保存: {outp}")


if __name__ == "__main__":
    main()
