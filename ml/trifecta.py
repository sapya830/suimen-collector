"""1着確率 → 3連単(1-2-3着)確率へ Plackett-Luce で引き伸ばす。

Plackett-Luce モデル
====================
各艇の「強さ」s_i>0 を与えると、着順 (a→b→c) の確率は逐次的に:

    P(1着=a)        = s_a / Σ s
    P(2着=b | a)    = s_b / (Σ s - s_a)
    P(3着=c | a,b)  = s_c / (Σ s - s_a - s_b)
    P(a-b-c)        = 上の積

強さ s_i にはモデルの1着確率 p_i を用いる（相対値のみ効くので p の正規化は任意）。
これは1着確率が正確なら2・3着の確率も一次近似で得られる、実務標準の方法。
※着順ごとの固有バイアス（2着の力学が1着と違う等）は捉えないため、
  さらに精度を上げるなら着別モデルや順位学習へ拡張する（後日タスク）。

主API:
  trifecta_probs(p)  -> (combos, probs)
      p: 長さ6 の1着確率（index0..5 が艇番1..6）。
      combos: list[str] '1-2-3' 形式（120通り）, probs: np.ndarray 同順。
"""
from __future__ import annotations

from itertools import permutations

import numpy as np

# 艇番1..6 の 3つ順列（120通り）を一度だけ生成
_PERMS = list(permutations(range(6), 3))
_COMBO_STR = [f"{a+1}-{b+1}-{c+1}" for a, b, c in _PERMS]


def trifecta_probs(p) -> tuple[list[str], np.ndarray]:
    """長さ6の1着確率 p から120通りの3連単確率を返す。"""
    s = np.asarray(p, dtype=float)
    s = np.clip(s, 1e-9, None)
    S = s.sum()
    out = np.empty(len(_PERMS))
    for k, (a, b, c) in enumerate(_PERMS):
        pa = s[a] / S
        pb = s[b] / (S - s[a])
        pc = s[c] / (S - s[a] - s[b])
        out[k] = pa * pb * pc
    return _COMBO_STR, out


def trifecta_matrix(P) -> np.ndarray:
    """(N,6) の1着確率行列 → (N,120) の3連単確率行列（ベクトル化）。

    列順は COMBOS と一致。多レースを一括処理する用。
    """
    s = np.clip(np.asarray(P, dtype=float), 1e-9, None)   # (N,6)
    S = s.sum(axis=1, keepdims=True)                       # (N,1)
    idx = np.array(_PERMS)                                 # (120,3)
    a, b, c = idx[:, 0], idx[:, 1], idx[:, 2]
    sa = s[:, a]                                           # (N,120)
    sb = s[:, b]
    sc = s[:, c]
    pa = sa / S
    pb = sb / (S - sa)
    pc = sc / (S - sa - sb)
    return pa * pb * pc


def place_probs(p) -> dict[str, list[float]]:
    """1着確率 p(長さ6) → 各艇の (1着/2連対/3連対) 確率。

    120通りの3連単確率を周辺化して求める（モデルと厳密に整合）:
      top1[i] = Σ P(組) for iが1着
      top2[i] = Σ P(組) for iが1〜2着
      top3[i] = Σ P(組) for iが1〜3着
    戻り値: {"top1":[6], "top2":[6], "top3":[6]}（index0..5=艇1..6）。
    検算: Σtop1=1, Σtop2=2, Σtop3=3。
    """
    _, pr = trifecta_probs(p)
    top1 = [0.0] * 6
    top2 = [0.0] * 6
    top3 = [0.0] * 6
    for k, (a, b, c) in enumerate(_PERMS):
        w = pr[k]
        top1[a] += w
        top2[a] += w; top2[b] += w
        top3[a] += w; top3[b] += w; top3[c] += w
    return {"top1": top1, "top2": top2, "top3": top3}


COMBOS = _COMBO_STR
