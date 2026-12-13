"""「当たれば最低でも投資額の X% は戻る」配分で買い目を広げる買い方の検証。2026-12-10（saku の提案）。本番は変えない。

- 買い目: 確率の高い順に足していき、合成オッズ O=1/Σ(1/o) が floor（0.9 / 1.0 / 1.2 / 1.5 / 2.0）を下回る直前まで広げる
  （最大 maxn 点）。配分は払戻均等（どれが当たっても 投資額×O が戻る）。
- 確率: (a) 補正確率（paper の組み合わせモデル、月次WF、analysis/wf/padj_wf.npz） (b) 市場確率（60秒前オッズ）
- 期間 2026-10-01〜12-08（8,331R）。判定は60秒前オッズ、払戻は確定配当（締切までのオッズ変動で「最低X%」は崩れうる）。
"""
import json
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
W = ROOT / "analysis" / "wf"
z = np.load(W / "padj_wf.npz", allow_pickle=True)
ri, ci, padj = z["ri"], z["ci"], z["padj"]
DATES, O, WIN, AMT, Q60 = z["dates"].astype(str), z["O"], z["win"], z["amt"].astype(float), z["q60"]
N = len(DATES)
PA = Q60.copy(); ok = ~np.isnan(padj); PA[ri[ok], ci[ok]] = padj[ok]
has = np.zeros(N, bool); has[ri[ok]] = True
valid = has & (WIN >= 0)
ODn = np.where(np.isnan(O) | (O <= 0), np.inf, O)
idx = np.where(valid)[0]


def evaluate(PR, floor, maxn):
    rets, pts, hits, synth, worst = [], [], [], [], []
    for i in idx:
        order = np.argsort(-PR[i])
        inv = 0.0; S = []
        for k in order:
            if not np.isfinite(ODn[i, k]): continue
            if 1 / (inv + 1 / ODn[i, k]) < floor or len(S) >= maxn: break
            inv += 1 / ODn[i, k]; S.append(k)
        if not S: continue
        h = WIN[i] in S
        # 払戻均等: 1単位を 1/o に比例配分。確定配当で精算
        r = (1 / ODn[i, WIN[i]]) / inv * AMT[i] / 100 if h else 0.0
        rets.append(r); pts.append(len(S)); hits.append(h); synth.append(1 / inv)
        if h: worst.append(r)
    rets = np.array(rets); cum = np.cumsum(rets - 1)
    dd = float((np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]).max())
    # 連敗（外れが続いた最長）
    ls = m = 0
    for h in hits:
        m = 0 if h else m + 1; ls = max(ls, m)
    return {"races": len(rets), "avg_points": round(float(np.mean(pts)), 1), "avg_synth_odds": round(float(np.mean(synth)), 2),
            "hit_rate": round(float(np.mean(hits)), 3), "roi": round(float(rets.mean()), 4),
            "hit_return_min": round(float(np.min(worst)), 2) if worst else None,
            "hit_return_below_0.9": round(float(np.mean(np.array(worst) < 0.9)), 3) if worst else None,
            "max_dd_units": round(dd, 1), "max_losing_streak": ls}


out = {}
for name, PR in (("adj", PA), ("market", Q60)):
    for floor in (0.9, 1.0, 1.2, 1.5, 2.0):
        r = evaluate(PR, floor, 30); out[f"{name}_floor{floor}"] = r
        print(name, floor, r, flush=True)
(W / "wide_floor.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print("DONE", flush=True)
