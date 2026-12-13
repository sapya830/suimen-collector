"""UI第3段階（AI搭載の見せ方）の表示根拠チェック。2026-12-14、読み取りのみ・表示専用。

現行の表示モデル ml/models (pre/post, 学習〜2026-08, 較正2026-09) と的中率較正 (2026-10 で学習) を、
どちらにも使っていない 2026-11-01〜12-09 に当てて、画面に出す数字の「当たり具合」を確かめる。
  1. 印（AI 1着確率の順位 ◎○▲△）ごとの 予測1着/2連対/3連対率 と 実際、市場（60秒前3連単オッズ逆算）の1着率
  2. 3連単の期待値（補正後確率×60秒前オッズ、生確率×オッズ）の帯ごとの 的中率・回収率（払戻は確定配当）、
     EV≥1.0 / ≥1.2 はレース単位ブートストラップ95%CI
racer 表は 2026後期（5〜10月の成績）なので 11月以降のレースには未来情報が入らない（10月は除外）。
出力: analysis/ui_stage3/ai_display_check.json
"""
import json, sqlite3, sys, time
from pathlib import Path
import numpy as np, pandas as pd
DATA = Path("/mnt/c/Users/saqya/suimen-collector"); sys.path.insert(0, str(DATA))
OUT = Path(__file__).resolve().parent
from ml.predict import load_model
from ml.trifecta import trifecta_matrix, COMBOS
from ml.hitrate import calibrate
T0 = time.time()
def log(*a): print(f"[{time.time()-T0:5.0f}s]", *a, flush=True)
START, END = "2026-11-01", "2026-12-09"
conn = sqlite3.connect(f"file:{DATA}/suimen.db?mode=ro", uri=True, timeout=60)
res = pd.read_sql_query(f"select race_id, lane, rank from result where race_id in (select id from race where race_date between '{START}' and '{END}')", conn)
res["rk"] = pd.to_numeric(res["rank"], errors="coerce")
rk = {(r.race_id, r.lane): r.rk for r in res.itertuples()}
pay = pd.read_sql_query(f"select race_id, combo, amount from payout where bet_type='3t' and race_id in (select id from race where race_date between '{START}' and '{END}')", conn).dropna()
cidx = {c: i for i, c in enumerate(COMBOS)}
win, amt = {}, {}
for r in pay.itertuples():
    if r.combo in cidx:
        win.setdefault(r.race_id, set()).add(cidx[r.combo]); amt.setdefault(r.race_id, {})[cidx[r.combo]] = r.amount
bz = np.load(DATA / "analysis/wf/boards.npz", allow_pickle=True)
o60 = {int(r): o for r, o, d in zip(bz["rid"], bz["O60"], bz["dates"]) if START <= str(d) <= END}
log("results", len(win), "boards", len(o60))

def preds(stage):
    fs = [DATA / f"analysis/wf/{stage}_retrain/feat_{m}.parquet" for m in ("2026-11", "2026-12")]
    df = pd.concat([pd.read_parquet(f) for f in fs if f.exists()], ignore_index=True)
    df = df[(df.race_date.astype(str) >= START) & (df.race_date.astype(str) <= END)]
    model, iso, feats = load_model(stage, str(DATA / "ml/models"))
    for f in feats:
        if f not in df.columns: df[f] = np.nan
    X = df[feats].apply(pd.to_numeric, errors="coerce")
    df["p"] = np.clip(iso.predict(model.predict(X)), 1e-6, None)
    df = df[df.groupby("race_id").lane.transform("count") == 6]
    df["p"] = df.p / df.groupby("race_id").p.transform("sum")
    pv = df.pivot(index="race_id", columns="lane", values="p")
    keep = [r for r in pv.index if r in win]
    return np.array(keep), pv.loc[keep].to_numpy()

def boot(per_race_stake, per_race_ret, B=2000, seed=0):
    rng = np.random.default_rng(seed); n = len(per_race_stake)
    if n == 0: return None
    idx = rng.integers(0, n, (B, n))
    r = per_race_ret[idx].sum(1) / np.maximum(per_race_stake[idx].sum(1), 1)
    return [round(float(np.percentile(r, 2.5)), 4), round(float(np.percentile(r, 97.5)), 4)]

out = {"period": f"{START}..{END}（表示モデルの学習・較正、的中率補正の学習（10月）に未使用）", "made": time.strftime("%Y-%m-%d %H:%M")}
MARKS = ["◎", "○", "▲", "△", "5位", "6位"]
for stage in ("pre", "post"):
    rids, P = preds(stage); log(stage, "races", len(rids))
    tri = trifecta_matrix(P)  # (n,120)
    # 2連対・3連対の予測（3連単確率から）
    t2 = np.zeros_like(P); t3 = np.zeros_like(P)
    for k, c in enumerate(COMBOS):
        a, b, cc = (int(x) - 1 for x in c.split("-"))
        t2[:, a] += tri[:, k]; t2[:, b] += tri[:, k]
        t3[:, a] += tri[:, k]; t3[:, b] += tri[:, k]; t3[:, cc] += tri[:, k]
    order = np.argsort(-P, axis=1)
    marks = []
    for m in range(6):
        lanes = order[:, m]
        ii = np.arange(len(rids))
        act = np.array([rk.get((int(r), int(l) + 1), np.nan) for r, l in zip(rids, lanes)])
        ok = ~np.isnan(act)
        mk = []
        for j, r in enumerate(rids):
            o = o60.get(int(r))
            if o is None or not np.isfinite(o).any(): mk.append(np.nan); continue
            inv = np.where(np.isfinite(o) & (o > 0), 1 / o, 0); s = inv.sum()
            l = lanes[j] + 1
            mk.append(sum(inv[k] for k, c in enumerate(COMBOS) if c[0] == str(l)) / s if s else np.nan)
        mk = np.array(mk)
        marks.append({"mark": MARKS[m], "n": int(ok.sum()),
                      "pred_win": round(float(P[ii, lanes][ok].mean()), 4), "act_win": round(float((act[ok] == 1).mean()), 4),
                      "mkt_win": round(float(np.nanmean(mk[ok])), 4), "n_mkt": int((ok & ~np.isnan(mk)).sum()),
                      "pred_top2": round(float(t2[ii, lanes][ok].mean()), 4), "act_top2": round(float((act[ok] <= 2).mean()), 4),
                      "pred_top3": round(float(t3[ii, lanes][ok].mean()), 4), "act_top3": round(float((act[ok] <= 3).mean()), 4)})
    # 期待値の帯
    has = np.array([int(r) in o60 for r in rids])
    R, T = rids[has], tri[has]
    O = np.stack([o60[int(r)] for r in R]).astype(float)
    C = np.stack([calibrate(T[i], stage) for i in range(len(R))])
    H = np.zeros_like(T, bool); A = np.zeros_like(T)
    for i, r in enumerate(R):
        for k in win[int(r)]: H[i, k] = True; A[i, k] = amt[int(r)][k]
    valid = np.isfinite(O) & (O > 0)
    ev = {}
    for name, PP in (("cal", C), ("raw", T)):
        E = np.where(valid, PP * O, np.nan)
        bands = []
        for lo, hi in ((0, 0.8), (0.8, 1.0), (1.0, 1.2), (1.2, 1.5), (1.5, 99), (1.0, 99), (1.2, 99)):
            sel = (E >= lo) & (E < hi)
            n = int(sel.sum())
            stake = sel.sum(1) * 100.0; ret = np.where(sel & H, A, 0).sum(1)
            rr = stake > 0
            bands.append({"lo": lo, "hi": hi, "bets": n, "races": int(rr.sum()),
                          "hit": round(float(H[sel].mean()), 4) if n else None,
                          "roi": round(float(ret.sum() / stake.sum()), 4) if n else None,
                          "ci95": boot(stake[rr], ret[rr]) if (n and lo >= 1.0 and hi == 99) else None,
                          "mean_ev": round(float(np.nanmean(E[sel])), 4) if n else None})
        ev[name] = bands
    out[stage] = {"n_races": int(len(rids)), "n_with_odds60": int(has.sum()), "marks": marks, "ev": ev}
    log(stage, "done")
(OUT / "ai_display_check.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
log("saved")
