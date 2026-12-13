"""負けやすいレースを見送る（レース選別）条件の検証。2026-12-10（saku の提案）。本番は変えない。

- 買い方は固定: 補正確率の高い順に、合成オッズ1.5倍を割る直前まで（平均約11点）、払戻均等。
  （wf_wide_floor.py の floor=1.5。全レース買うと回収率約75%）
- レースごとの指標で区切り、前半（〜11/15）で良かった区分が後半（11/16〜12/08）でも良いかを見る。
  指標: 市場の堅さ（1番人気の市場確率）、補正と市場のずれ（Σ|p−q|）、補正の自信（上位目の補正/市場比）、
        60秒前から確定までの1号艇系オッズ変動は使わない（締切後の情報になるため）、場、レース番号、時間帯。
"""
import json, sqlite3
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
W = ROOT / "analysis" / "wf"
z = np.load(W / "padj_wf.npz", allow_pickle=True)
ri, ci, padj = z["ri"], z["ci"], z["padj"]
RID, DATES, O, WIN, AMT, Q60 = z["rid"].astype(int), z["dates"].astype(str), z["O"], z["win"], z["amt"].astype(float), z["q60"]
N = len(RID)
PA = Q60.copy(); ok = ~np.isnan(padj); PA[ri[ok], ci[ok]] = padj[ok]
has = np.zeros(N, bool); has[ri[ok]] = True
valid = has & (WIN >= 0)
ODn = np.where(np.isnan(O) | (O <= 0), np.inf, O)

ret = np.full(N, np.nan); pts = np.zeros(N)
for i in np.where(valid)[0]:
    inv = 0.0; S = []
    for k in np.argsort(-PA[i]):
        if not np.isfinite(ODn[i, k]): continue
        if 1 / (inv + 1 / ODn[i, k]) < 1.5 or len(S) >= 30: break
        inv += 1 / ODn[i, k]; S.append(k)
    if not S: continue
    pts[i] = len(S)
    ret[i] = (1 / ODn[i, WIN[i]]) / inv * AMT[i] / 100 if WIN[i] in S else 0.0
use = ~np.isnan(ret)

conn = sqlite3.connect(f"file:{ROOT/'suimen.db'}?mode=ro", uri=True, timeout=30)
meta = {r[0]: r[1:] for r in conn.execute(f"SELECT id, jcd, race_no, close_at FROM race WHERE id IN ({','.join(map(str, RID[use]))})")}
venue = np.array([str(meta.get(r, (None,))[0]) for r in RID])
rno = np.array([int(meta.get(r, (0, 0))[1] or 0) for r in RID])
hour = np.array([int(str(meta.get(r, (0, 0, '00:00'))[2] or '00:00')[:2]) for r in RID])

fav = np.nanmax(Q60, 1)
gap = np.nansum(np.abs(PA - Q60), 1)
top = np.argmax(PA, 1); conf = PA[np.arange(N), top] / np.maximum(Q60[np.arange(N), top], 1e-6)
tune = DATES < "2026-11-16"; test = ~tune


def stat(m):
    m = m & use
    if m.sum() == 0: return None
    r = ret[m]; cum = np.cumsum(r[np.argsort(DATES[m], kind="stable")] - 1)
    dd = float((np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]).max())
    return {"races": int(m.sum()), "roi": round(float(r.mean()), 4), "hit": round(float((r > 0).mean()), 3), "max_dd": round(dd, 1)}


def buckets(name, x, edges):
    out = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        b = (x >= lo) & (x < hi)
        out.append({"bin": [lo, hi], "tune": stat(b & tune), "test": stat(b & test)})
    return {name: out}


res = {"all": {"tune": stat(tune), "test": stat(test)}}
res.update(buckets("fav_market_prob", fav, [0, 0.08, 0.12, 0.16, 0.22, 1]))
res.update(buckets("adj_vs_market_gap", gap, [0, 0.05, 0.1, 0.15, 0.25, 9]))
res.update(buckets("top_conf_ratio", conf, [0, 0.95, 1.05, 1.15, 1.3, 99]))
res.update(buckets("race_no", rno, [1, 4, 7, 10, 13]))
res.update(buckets("hour", hour, [0, 12, 15, 18, 24]))
# 場: 前半で回収率上位1/3の場だけ買ったら後半どうか
vs = sorted(set(venue[use]))
vroi = {v: stat((venue == v) & tune) for v in vs}
good = [v for v, s in sorted(vroi.items(), key=lambda kv: -(kv[1] or {"roi": 0})["roi"]) if s and s["races"] >= 80][: len(vs) // 3]
res["venue_top_third_by_tune"] = {"venues": good, "tune": stat(np.isin(venue, good) & tune), "test": stat(np.isin(venue, good) & test)}
(W / "skip_races.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(res["all"]))
for k, v in res.items():
    if k == "all": continue
    if isinstance(v, list):
        for b in v: print(k, b["bin"], "tune", (b["tune"] or {}).get("races"), (b["tune"] or {}).get("roi"), "| test", (b["test"] or {}).get("races"), (b["test"] or {}).get("roi"))
    else: print(k, v)
print("DONE")
