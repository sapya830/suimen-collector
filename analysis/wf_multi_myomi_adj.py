"""paper の補正確率（3連単組み合わせモデル、月次WF）で「複数点・合成オッズ」の妙味を検証。2026-12-10
本番は変えない。

- 補正確率は analysis/wf_combo.py（ステップ2b、単点で 30倍未満・EV>1.0 が10〜12月109%）と同じ手順で作る。
  そのスクリプトの 1〜48 行（特徴量作成と月次WF学習）をそのまま実行し、各月をそれ以前のデータだけで学習した
  out-of-sample の確率 padj を得る（オッズ100倍未満の目のみ。100倍以上の目は市場確率 q60 を使う）。
  結果は analysis/wf/padj_wf.npz に保存（再実行時は再利用）。
- 判定と評価は wf_multi_myomi.py と同じ:
  集合 S の 合成オッズ O=1/Σ(1/o)、補正合計確率 P=Σp、P×O と O の下限で「妙味あり」
  払戻均等（60秒前オッズで 1/o に比例配分）、払戻は確定配当。1レース1単位。
- 期間: 補正確率がある 2026-09〜12-08。条件選び 〜11/15、確認 11/16〜。
"""
import itertools, json, sys
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(__file__).resolve().parent.parent
W = ROOT / "analysis" / "wf"
CACHE = W / "padj_wf.npz"
sys.path.insert(0, str(ROOT))
import os
os.chdir(ROOT)

if not CACHE.exists():
    src = (ROOT / "analysis" / "wf_combo.py").read_text(encoding="utf-8").splitlines()
    g = {"__name__": "wf_combo_part", "__file__": str(ROOT / "analysis" / "wf_combo.py")}
    exec(compile("\n".join(src[:48]), "wf_combo.py[1:48]", "exec"), g)   # 特徴量作成＋月次WF（padj）
    np.savez(CACHE, ri=g["ri"], ci=g["ci"], padj=g["padj"], rid=g["rid"], dates=g["dates"], O=g["O"],
             win=g["win"], amt=g["amt"], q60=g["q60"])
    print("padj saved", flush=True)

z = np.load(CACHE, allow_pickle=True)
ri, ci, padj = z["ri"], z["ci"], z["padj"]
RID, DATES, O, WIN, AMT, Q60 = z["rid"], z["dates"].astype(str), z["O"], z["win"], z["amt"].astype(float), z["q60"]
N = len(RID)
# レース×120 の確率行列: 補正がある目は padj、ない目（100倍以上など）は市場 q60
PR = Q60.copy()
ok = ~np.isnan(padj)
PR[ri[ok], ci[ok]] = padj[ok]
has = np.zeros(N, bool); has[ri[ok]] = True          # 補正確率が出ている月のレース
valid = has & (WIN >= 0)
ODn = np.where(np.isnan(O) | (O <= 0), np.inf, O)
print("races with padj", int(valid.sum()), "months", sorted(set(d[:7] for d in DATES[valid])), flush=True)

ORD_P = np.argsort(-PR, axis=1)
EVi = np.where(np.isfinite(ODn), PR * np.where(np.isfinite(ODn), ODn, 0), -1)
ORD_E = np.argsort(-EVi, axis=1)


def select(method, cov, maxn, cap):
    S = np.zeros((N, 120), bool)
    if method == "prob":
        cp = np.cumsum(np.take_along_axis(PR, ORD_P, 1), 1)
        k = np.minimum((cp < cov).sum(1) + 1, maxn)
        for i in np.where(valid)[0]: S[i, ORD_P[i, :k[i]]] = True
    else:  # 補正確率×オッズの高い順（オッズ cap 未満）
        for i in np.where(valid)[0]:
            c = [x for x in ORD_E[i] if ODn[i, x] < cap][:maxn]
            S[i, c] = True
    return S & np.isfinite(ODn)


def run(S, evmin, omin, mask):
    inv = np.where(S, 1 / ODn, 0).sum(1)
    Osyn = np.where(inv > 0, 1 / np.where(inv > 0, inv, 1), 0)
    Psum = np.where(S, PR, 0).sum(1); EV = Psum * Osyn; n = S.sum(1)
    sel = mask & valid & (n > 0) & (EV >= evmin) & (Osyn >= omin)
    if sel.sum() == 0: return None
    w = np.maximum(WIN, 0)
    hit = S[np.arange(N), w] & (WIN >= 0)
    ret = np.where(hit, (1 / ODn[np.arange(N), w]) / np.where(inv > 0, inv, 1) * AMT / 100, 0)
    ret_eq = np.where(hit, AMT / 100 / np.maximum(n, 1), 0)
    r = ret[sel]; order = np.argsort(DATES[sel], kind="stable"); cum = np.cumsum(r[order] - 1)
    dd = float((np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]).max())
    mon = {m: round(float(ret[sel & (np.char.startswith(DATES, m))].mean()), 3)
           for m in sorted(set(d[:7] for d in DATES[sel]))}
    return {"races": int(sel.sum()), "avg_points": round(float(n[sel].mean()), 2), "avg_synth_odds": round(float(Osyn[sel].mean()), 2),
            "hit_rate": round(float(hit[sel].mean()), 4), "roi_payout_equal": round(float(r.mean()), 4),
            "roi_equal_stake": round(float(ret_eq[sel].mean()), 4), "max_dd_units": round(dd, 1),
            "model_expected": round(float(EV[sel].mean()), 3), "by_month": mon}


tune = DATES < "2026-11-16"; test = ~tune
res = []
configs = [("prob", c, k, 999) for c in (0.3, 0.4, 0.5, 0.6) for k in (4, 6, 8, 10)] + \
          [("ev", 0, k, cap) for k in (2, 3, 4, 6) for cap in (30, 50, 100)]
for method, cov, maxn, cap in configs:
    S = select(method, cov, maxn, cap)
    for evmin in (0.95, 1.0, 1.05, 1.1, 1.2):
        for omin in (1.5, 2.0, 3.0, 5.0):
            a = run(S, evmin, omin, tune)
            if not a or a["races"] < 150: continue
            b = run(S, evmin, omin, test)
            res.append({"method": method, "cov": cov, "maxn": maxn, "cap": cap, "ev_min": evmin, "synth_odds_min": omin,
                        "tune": a, "test": b})
    print(method, cov, maxn, cap, "done", flush=True)
res.sort(key=lambda x: -x["tune"]["roi_payout_equal"])
top = res[:10]
out = {"period": "tune 2026-09..11-15 / test 11-16..12-08", "races": int(valid.sum()),
       "tune_races": int((valid & tune).sum()), "test_races": int((valid & test).sum()), "n_configs": len(res),
       "baseline_prob_cov40_max6": run(select("prob", 0.4, 6, 999), 0, 0, np.ones(N, bool)),
       "top10_by_tune": top,
       "top10_test_mean": round(float(np.mean([r["test"]["roi_payout_equal"] for r in top if r["test"]])), 4) if top else None,
       "top10_test_over_100": sum(1 for r in top if r["test"] and r["test"]["roi_payout_equal"] > 1.0),
       "configs_test_over_100_with_tune_over_100": sum(1 for r in res if r["tune"]["roi_payout_equal"] > 1 and r["test"] and r["test"]["roi_payout_equal"] > 1 and r["test"]["races"] >= 100),
       "configs_tune_over_100": sum(1 for r in res if r["tune"]["roi_payout_equal"] > 1)}
(W / "multi_myomi_adj.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print("DONE", flush=True)
print(json.dumps({k: v for k, v in out.items() if k != "top10_by_tune"}, ensure_ascii=False), flush=True)
for r in top:
    print(r["method"], r["cov"], r["maxn"], r["cap"], r["ev_min"], r["synth_odds_min"], "| tune", r["tune"]["races"], r["tune"]["roi_payout_equal"],
          "| test", (r["test"] or {}).get("races"), (r["test"] or {}).get("roi_payout_equal"), (r["test"] or {}).get("by_month"), flush=True)
