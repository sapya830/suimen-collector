"""合成オッズと均等払い資金配分。

合成オッズ = 1 / Σ(1/各オッズ)  … 複数の買い目を「均等払い」で買ったときの実効オッズ。
均等払い       … どの買い目が当たっても払戻が同じになるよう賭け金を配分（stake ∝ 1/odds）。
                その配分では、的中時の払戻 ≒ 合成オッズ × 総賭け金。

■ 重要（正直な位置づけ）
  合成オッズは「買い方・資金管理」の道具であって、**期待値を+にはしない**。
  控除25%の市場では、どんな配分でも 期待ROI ≒ 買い目の平均EV（<1）に収束する。
  合成オッズが役立つのは:
    - 点数を増やしすぎて実効オッズが1.0を割る「トリガミ(的中しても損)」を防ぐ
    - 「的中したら最低○倍は返る」という下限を担保して買い目数を決める
    - 高配当狙いのとき、広げすぎで妙味が消えていないかを一目で確認する
  つまり“妙味の発見”ではなく“妙味を殺さない買い方”のための指標。

主API:
  synthetic_odds(odds_list)                      -> 合成オッズ
  equal_payout_plan(combo_odds, budget)          -> 均等払い配分＋合成オッズ＋的中時収支
  select_for_target(cands, budget, min_synth=..) -> 合成オッズが下限以上になるよう買い目選抜
"""
from __future__ import annotations

from dataclasses import dataclass


def synthetic_odds(odds_list) -> float | None:
    """合成オッズ = 1 / Σ(1/odds)。有効なオッズが無ければ None。"""
    inv = sum(1.0 / o for o in odds_list if o and o > 0)
    return (1.0 / inv) if inv > 0 else None


@dataclass
class Plan:
    stakes: dict         # {combo: 賭け金(円)}
    spent: int           # 実際の総賭け金(unit丸め後)
    synthetic_odds: float | None
    returns: dict        # {combo: 的中時払戻(円)}
    min_return: int      # 一番少ない的中時払戻
    profit_if_hit_min: int   # 最悪の的中でも出る利益(=min_return - spent)
    trigami: bool        # True=どれか当たっても損(min_return < spent)


def equal_payout_plan(combo_odds: dict, budget: float, unit: int = 100) -> Plan:
    """均等払い配分。stake_i ∝ 1/odds_i で総額≒budget、unit単位に丸める。

    的中時払戻(combo) = stake_i × odds_i。丸めのため完全一致はしないので
    各combo の払戻・最小払戻・トリガミ判定も返す。
    """
    valid = {c: o for c, o in combo_odds.items() if o and o > 0}
    if not valid:
        return Plan({}, 0, None, {}, 0, 0, True)
    tot_inv = sum(1.0 / o for o in valid.values())
    R = budget / tot_inv                       # 目標の共通払戻(=合成オッズ×budget)
    stakes, returns = {}, {}
    for c, o in valid.items():
        s = int(round((R / o) / unit) * unit)
        if s < unit:
            s = unit                           # 最低1単位
        stakes[c] = s
        returns[c] = int(round(s * o))
    spent = sum(stakes.values())
    synth = synthetic_odds(list(valid.values()))
    min_ret = min(returns.values())
    return Plan(stakes, spent, synth, returns, min_ret, min_ret - spent, min_ret < spent)


def select_for_target(cands, budget: float, min_synth: float = 1.0,
                      max_points: int | None = None, order: str = "prob",
                      unit: int = 100) -> Plan:
    """合成オッズが min_synth 以上を保てる範囲で買い目を採用し、均等払い配分を返す。

    cands: list[(combo, odds, prob)]。order='prob'は的中重視(確率降順)、
           'odds'は高配当重視(オッズ降順)で追加していく。
    点数を増やすほど合成オッズは下がるので、min_synth を割る直前で止める。
    """
    key = (lambda x: x[2]) if order == "prob" else (lambda x: x[1])
    ordered = sorted([c for c in cands if c[1] and c[1] > 0], key=key, reverse=True)
    chosen: dict = {}
    for combo, odds, _p in ordered:
        trial = dict(chosen); trial[combo] = odds
        s = synthetic_odds(list(trial.values()))
        if s is not None and s >= min_synth:
            chosen = trial
            if max_points and len(chosen) >= max_points:
                break
        # min_synth を割るならその買い目は採用しない（高配当側は特に効く）
    return equal_payout_plan(chosen, budget, unit)
