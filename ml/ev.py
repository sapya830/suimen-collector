"""期待値(EV)選別と資金配分（Kelly）。ライブ推論とバックテスト両用。

考え方
======
- 各3連単の目 c について EV = p_model(c) × odds(c)。EV>1 が「妙味あり(期待値プラス)」。
- 控除25%があるため、EV>1 の目だけを選んで賭けるのが黒字化の必須条件。
- 資金配分は **フラクショナルKelly**（独立近似）:
    f = (p*odds - 1) / (odds - 1)      # フルKelly比（1点あたり）
    stake = kelly_frac * f * bankroll   # 安全率 kelly_frac(既定0.25)を掛ける
  3連単は1レースで1目しか的中しない排他事象のため、独立Kellyは僅かに過剰。
  安全率と予算上限(cap)で抑える。合計が予算を超えたら比例縮小する。

主API
  latest_odds_board(conn, race_id, bet_type='3t') -> {combo: odds}
  select_ev_bets(probs, odds, ev_threshold=1.0, max_points=None) -> list[Bet]
  kelly_stakes(bets, bankroll, kelly_frac=0.25, budget=None, min_stake=100, unit=100)

`probs` は {combo: p}（ml.trifecta.trifecta_probs 由来）、`odds` は {combo: odds}。
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass


@dataclass
class Bet:
    combo: str
    p: float          # モデル確率
    odds: float       # オッズ(倍)
    ev: float         # p*odds
    stake: int = 0    # 配分額(円)


def latest_odds_board(conn: sqlite3.Connection, race_id: int,
                      bet_type: str = "3t") -> dict[str, float]:
    """締切直近スナップショット（最新fetched_at）の {combo: odds} を返す。"""
    row = conn.execute(
        "SELECT MAX(fetched_at) FROM odds_ts WHERE race_id=? AND bet_type=?",
        (race_id, bet_type)).fetchone()
    if not row or row[0] is None:
        return {}
    latest = row[0]
    q = ("SELECT combo, odds FROM odds_ts "
         "WHERE race_id=? AND bet_type=? AND fetched_at=? AND odds IS NOT NULL")
    return {c: float(o) for c, o in conn.execute(q, (race_id, bet_type, latest))}


def select_ev_bets(probs: dict[str, float], odds: dict[str, float],
                   ev_threshold: float = 1.0,
                   max_points: int | None = None) -> list[Bet]:
    """EV>閾値の目を EV 降順で選ぶ。max_points で点数上限。"""
    bets = []
    for combo, p in probs.items():
        o = odds.get(combo)
        if o is None or o <= 1.0:
            continue
        ev = p * o
        if ev > ev_threshold:
            bets.append(Bet(combo=combo, p=p, odds=o, ev=ev))
    bets.sort(key=lambda b: b.ev, reverse=True)
    if max_points is not None:
        bets = bets[:max_points]
    return bets


def kelly_stakes(bets: list[Bet], bankroll: float, kelly_frac: float = 0.25,
                 budget: float | None = None, min_stake: int = 100,
                 unit: int = 100, cap_frac: float = 0.05) -> list[Bet]:
    """フラクショナルKellyで各目に配分（円、unit単位に丸め）。

    budget   … このレースに使う上限額（既定 bankroll 全額を許容だが cap で抑制）
    cap_frac … 1目あたりの上限（bankroll 比）。過度な集中を防ぐ。
    """
    if not bets:
        return bets
    budget = budget if budget is not None else bankroll
    raw = []
    for b in bets:
        f = (b.p * b.odds - 1.0) / (b.odds - 1.0)   # フルKelly比
        f = max(0.0, f) * kelly_frac
        f = min(f, cap_frac)
        raw.append(f * bankroll)
    total = sum(raw)
    if total > budget and total > 0:                 # 予算超過は比例縮小
        raw = [x * budget / total for x in raw]
    for b, amt in zip(bets, raw):
        s = int(round(amt / unit) * unit)
        b.stake = s if s >= min_stake else 0
    return [b for b in bets if b.stake > 0]


def recommend(conn, race_id: int, probs: dict[str, float], bankroll: float,
              ev_threshold: float = 1.0, max_points: int | None = None,
              kelly_frac: float = 0.25, budget: float | None = None) -> list[Bet]:
    """ライブ用ワンショット: 最新オッズ取得→EV選別→Kelly配分。"""
    odds = latest_odds_board(conn, race_id)
    bets = select_ev_bets(probs, odds, ev_threshold, max_points)
    return kelly_stakes(bets, bankroll, kelly_frac, budget)
