"""[指摘1 補足] 実測の締切60秒前単勝オッズでの直接検証（2026-12-09〜、suimen 実データ、払戻=確定オッズ）。読み取りのみ。"""
import numpy as np, sys
z = np.load(sys.argv[1]); O60 = z['w_O60']; OF = z['w_OF']; wl = z['w_wl']; secs = z['w_secs']
n = len(wl); print('races', n, 'board sec before close median', np.median(secs), 'p95', np.percentile(secs, 95))
for lo in (3, 5):
    for name, D in (('60s', O60[:, 0]), ('final', OF[:, 0])):
        s = np.isfinite(D) & (D >= lo) & np.isfinite(OF[:, 0]); hit = (wl == 0) & s
        R = np.where(hit, OF[:, 0] * 100, 0)[s]
        if s.sum() == 0: print(lo, name, 0); continue
        rng = np.random.default_rng(0); bs = [R[rng.integers(0, len(R), len(R))].mean() / 100 for _ in range(2000)]
        print(f'L1>={lo} select by {name}: n={s.sum()} hit={hit.sum()} roi={R.mean()/100:.3f} ci95=[{np.percentile(bs,2.5):.3f},{np.percentile(bs,97.5):.3f}]')
