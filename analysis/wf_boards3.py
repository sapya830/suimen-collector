"""項目1用: 締切前オッズ時系列の追加特徴（締切60秒前までのスナップショットのみ使用＝先読みなし）。
対象は boards.npz＋extra_boards.npz の全レース。本番DBは読み取りのみ。出力 analysis/wf/boards3.npz
- 1着確率（3連単から逆算）の時刻別: 最初/15分/10分/5分/3分/2分/60秒前（各時刻以前で最新のスナップショット）
- 時系列統計: スナップショット数、60秒前板の鮮度（秒）、直近10分の傾き、変化の標準偏差、最大-最小
- 組み合わせ別オッズ板: 10分前・3分前・2分前"""
import sqlite3, sys, time
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ml.trifecta import COMBOS
W = Path("analysis/wf"); OD = Path("analysis/opendata"); T0 = time.time()
cidx = {c: i for i, c in enumerate(COMBOS)}; PA = np.array([int(x[0]) - 1 for x in COMBOS])
z = np.load(W / "boards.npz", allow_pickle=True); e = np.load(OD / "extra_boards.npz", allow_pickle=True)
rid = np.r_[z["rid"].astype(int), e["rid"].astype(int)]
c = sqlite3.connect("file:suimen.db?mode=ro", uri=True, timeout=60); c.execute("PRAGMA busy_timeout=60000")
ca = dict((r, (d, t)) for r, d, t in c.execute("SELECT id, race_date, close_at FROM race WHERE race_date>='2026-07-01'"))
N = len(rid); HZ = [None, 900, 600, 300, 180, 120, 60]
MW = np.full((N, len(HZ), 6), np.nan, np.float32); B = {k: np.full((N, 120), np.nan, np.float32) for k in (600, 180, 120)}
ST = np.full((N, 6, 3), np.nan, np.float32); NS = np.zeros(N, np.int16); LAG = np.full(N, np.nan, np.float32)
def mk(o):
    q = np.where(np.isnan(o) | (o <= 0), 0, 1 / np.where(np.isnan(o) | (o <= 0), 1, o)); s = q.sum(); return q / s if s > 0 else q * np.nan
for k, r in enumerate(rid):
    d, t = ca[int(r)]; cu = datetime.strptime(f"{d} {t}", "%Y-%m-%d %H:%M") - timedelta(hours=9)
    lim = (cu - timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%S")
    rows = c.execute("SELECT fetched_at, combo, odds FROM odds_ts WHERE race_id=? AND bet_type='3t' AND fetched_at<=? ORDER BY fetched_at", (int(r), lim + "z")).fetchall()
    snaps = {}
    for fa, cb, v in rows:
        if fa[:19] > lim: continue
        o = snaps.setdefault(fa, np.full(120, np.nan))
        if cb in cidx and v: o[cidx[cb]] = v
    if not snaps: continue
    ts = sorted(snaps); secs = np.array([(cu - datetime.strptime(x[:19], "%Y-%m-%dT%H:%M:%S")).total_seconds() for x in ts])
    wm = np.stack([np.array([np.nansum(q[PA == l]) for l in range(6)]) for q in (mk(snaps[x]) for x in ts)])  # (S,6)
    NS[k] = len(ts); LAG[k] = secs[-1]
    for j, h in enumerate(HZ):
        idx = 0 if h is None else np.where(secs >= h)[0]
        if h is None: MW[k, j] = wm[0]
        elif len(idx): MW[k, j] = wm[idx[-1]]
    for h in B:
        idx = np.where(secs >= h)[0]
        if len(idx): B[h][k] = snaps[ts[idx[-1]]]
    lw = np.log(wm + 1e-6)
    rec = secs <= 600
    if rec.sum() >= 3:
        x = -secs[rec]; x = x - x.mean(); ST[k, :, 0] = (x[:, None] * (lw[rec] - lw[rec].mean(0))).sum(0) / (x ** 2).sum() * 60  # 1分あたり
    if len(ts) >= 3: ST[k, :, 1] = np.diff(lw, axis=0).std(0)
    ST[k, :, 2] = lw.max(0) - lw.min(0)
    if k % 2000 == 0: print(f"[{time.time()-T0:.0f}s]", k, len(ts), flush=True)
np.savez_compressed(W / "boards3.npz", rid=rid, MW=MW, B600=B[600], B180=B[180], B120=B[120], ST=ST, NS=NS, LAG=LAG)
print("DONE", N, f"{time.time()-T0:.0f}s", flush=True)
