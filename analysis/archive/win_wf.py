"""単勝の期待値ルール ウォークフォワード検証（読み取りのみ）。
入力: win_wf_prep.py の base.npz。出力: 出力先に grid.csv / summary.json。
  python3 win_wf.py base.npz OUTDIR [lane_bin|lane_win_bin]

後知恵補正: 判断時点の単勝オッズはアーカイブに無いので、suimen の実測ドリフトを抽選で当てる。
  - k シナリオ: 3連単から逆算した1着確率の動き g=p60/pF。判断時オッズ D=確定×g^(-k)、判断時p1=確定p1×g。
  - wd シナリオ: 実測の単勝オッズ比 r=O60/O確定（2026-12-09〜）。D=確定×r。p1 は確定のまま。
  払戻は常に確定オッズ（実際の払戻）。

2026-12-12 外部レビュー対応:
  - [指摘1] ドリフトの抽選プールを「枠×確率帯」に変更（既定 lane_bin）。旧版は「枠×勝敗×確率帯」で、
    アーカイブ各艇の実際の勝敗を見て g を選んでいた（結果で条件付け）。旧挙動は第3引数 lane_win_bin で再現できる。
  - [指摘4] CI を払戻の標準偏差による正規近似から、レース単位ブートストラップ（1000回、wf_combo と同じ方式）に変更。
    years_gt1 は検証年（2024・2025）だけで数える（test_years_gt1）。"""
import numpy as np, pandas as pd, json, sys, os
IN = sys.argv[1]; OUT = sys.argv[2]; os.makedirs(OUT, exist_ok=True)
POOL = sys.argv[3] if len(sys.argv) > 3 else 'lane_bin'
assert POOL in ('lane_bin', 'lane_win_bin')
z = np.load(IN); K = z['K']; OW = z['OW'].astype('float64'); PW = z['PW'].astype('float64'); P1 = z['P1'].astype('float64')
o = np.argsort(K, kind='stable'); K, OW, PW, P1 = K[o], OW[o], PW[o], P1[o]
Y = (K // 10**8).astype(int); N = len(K); WIN = (PW > 0)
P1 = np.nan_to_num(P1, nan=0.0)
TEST_YEARS = (2024, 2025)
print('races', N, 'years', np.unique(Y), 'pool', POOL, flush=True)
BINS = [0, .05, .1, .2, .35, .5, 1.01]
ab = np.clip(np.digitize(P1, BINS) - 1, 0, len(BINS) - 2)            # 3連単逆算p1の帯（kシナリオ用）
qOW = np.where(np.isfinite(OW) & (OW > 0), 1 / OW, 0); qOW = qOW / np.maximum(qOW.sum(1, keepdims=True), 1e-9)
abw = np.clip(np.digitize(qOW, BINS) - 1, 0, len(BINS) - 2)          # 単勝確定オッズ由来の確率帯（wdシナリオ用）

def build_pools(val, pbin, won, use_win):
    """val: (n,6) ドリフト値, pbin: (n,6) 確率帯, won: (n,6) bool。戻り: {(lane,w,bin): pool}"""
    pools = {}
    for l in range(6):
        ok_l = np.isfinite(val[:, l])
        for w in ((0, 1) if use_win else (None,)):
            allm = ok_l & ((won[:, l] == w) if use_win else True)
            for j in range(len(BINS) - 1):
                m = allm & (pbin[:, l] == j); pool = val[m, l]
                if len(pool) < 30: pool = val[allm, l]
                pools[(l, w, j)] = pool
    return pools

def sample(pools, bins_arch, seed, use_win):
    rng = np.random.default_rng(seed); G = np.ones((N, 6))
    for (l, w, j), pool in pools.items():
        m = (bins_arch[:, l] == j) & ((WIN[:, l] == w) if use_win else True); c = int(m.sum())
        if c and len(pool): G[m, l] = rng.choice(pool, c)
    return G

USE_WIN = (POOL == 'lane_win_bin')
# --- 3連単由来ドリフト ---
p60 = z['b_p60'].astype('float64'); pF = z['b_pF'].astype('float64'); wl = z['b_wl']
g = np.where(pF > 0, p60 / np.maximum(pF, 1e-9), 1.0); g = np.clip(g, 0.2, 5)
bwin = np.zeros_like(pF, bool); bwin[np.arange(len(wl)), wl] = True
pools3 = build_pools(g, np.digitize(pF, BINS) - 1, bwin, USE_WIN)
# --- 実測の単勝ドリフト ---
wO60 = z['w_O60'].astype('float64'); wOF = z['w_OF'].astype('float64'); wwl = z['w_wl']
okw = np.isfinite(wO60) & np.isfinite(wOF) & (wO60 > 0) & (wOF > 0)
r = np.where(okw, wO60 / np.where(okw, wOF, 1), np.nan); r = np.clip(r, 0.2, 5)
wwin = np.zeros_like(wOF, bool); wwin[np.arange(len(wwl)), wwl] = True
qF = np.where(okw, 1 / np.where(okw, wOF, 1), 0); qF = qF / np.maximum(qF.sum(1, keepdims=True), 1e-9)
poolsw = build_pools(r, np.digitize(qF, BINS) - 1, wwin, USE_WIN)

def boot_diff(a, b, B=2000, seed=0):
    rng = np.random.default_rng(seed)
    if len(a) < 2 or len(b) < 2: return [None, None]
    d = [rng.choice(a, len(a)).mean() - rng.choice(b, len(b)).mean() for _ in range(B)]
    return [float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))]
drift_stats = []
for src, val, won, okm in (('3t_g', np.log(g), bwin, np.isfinite(g)), ('win_r', np.log(r), wwin, np.isfinite(r))):
    for l in range(6):
        a = val[okm[:, l] & won[:, l], l]; b = val[okm[:, l] & ~won[:, l], l]
        drift_stats.append(dict(src=src, lane=l + 1, n_win=int(len(a)), n_lose=int(len(b)),
            mean_log_win=float(a.mean()) if len(a) else None, mean_log_lose=float(b.mean()) if len(b) else None,
            diff=float(a.mean() - b.mean()) if len(a) and len(b) else None, diff_ci=boot_diff(a, b)))
# --- rules ---
RULES = []
for lo in [2, 2.5, 3, 3.5, 4, 5]:
    for hi in [10, 20, 1e9]: RULES.append(('L1', dict(lo=lo, hi=hi)))
for th in [1.0, 1.05, 1.1, 1.2, 1.3]:
    for mo in [10, 20, 50]: RULES.append(('XP', dict(th=th, maxo=mo)))
for x in [0.25, 0.3, 0.35, 0.4, 0.45]: RULES.append(('R1', dict(x=x)))
for lo in [2.5, 3, 4]:
    for x in [0.35, 0.4, 0.45, 0.5]: RULES.append(('L1R', dict(lo=lo, x=x)))
def mask(fam, p, D, p1d):
    M = np.zeros((N, 6), bool)
    if fam == 'L1': M[:, 0] = (D[:, 0] >= p['lo']) & (D[:, 0] < p['hi'])
    elif fam == 'XP':
        M = (p1d * D >= p['th']) & (D < p['maxo']); M[:, 4:] &= ~(D[:, 4:] >= 10)
    elif fam == 'R1': M[:, 0] = (p1d[:, 0] > 0) & (p1d[:, 0] <= p['x'])
    elif fam == 'L1R': M[:, 0] = (D[:, 0] >= p['lo']) & (p1d[:, 0] > 0) & (p1d[:, 0] <= p['x'])
    return M
def metrics(M, rows, D, qw):
    Mr = M & rows[:, None]; n = int(Mr.sum())
    if n == 0: return dict(n=0)
    ret = PW[Mr]; hits = int((ret > 0).sum()); exp_hits = float(qw[Mr].sum())
    prof = (np.where(Mr, PW, 0) - 100 * Mr).sum(1)[rows]; cum = np.cumsum(prof)
    dd = float((np.maximum.accumulate(np.r_[0, cum])[1:] - cum).max())
    return dict(n=n, hits=hits, hit_rate=hits / n, roi=ret.sum() / (100 * n), maxdd_yen=dd,
                ae=hits / exp_hits if exp_hits else None, avg_odds_dec=float(D[Mr].mean()))
def boot_ci(M, rows, B=1000, seed=0):
    """レース単位ブートストラップ（買い目のあるレースを復元抽出）。"""
    Mr = M & rows[:, None]; S = 100.0 * Mr.sum(1); R = np.where(Mr, PW, 0).sum(1)
    m = S > 0; S, R = S[m], R[m]; n = len(S)
    if n == 0: return [None, None]
    rng = np.random.default_rng(seed); out = []
    for _ in range(B // 100):
        j = rng.integers(0, n, (100, n)); out.extend(R[j].sum(1) / S[j].sum(1))
    return [float(np.percentile(out, 2.5)), float(np.percentile(out, 97.5))]

SCEN = [('final', None, None, None)] + [(f'k{k}', '3t', k, s) for k in (1.0, 1.5, 2.0) for s in (11, 12, 13)] \
       + [('wd', 'win', 1.0, s) for s in (11, 12, 13)]
TR = (Y <= 2023); TE = (Y >= 2024)
def scen_arrays(src, k, seed):
    if src is None: return OW, P1
    if src == '3t':
        G = sample(pools3, ab, seed, USE_WIN); return OW * G ** (-k), P1 * G
    Rr = sample(poolsw, abw, seed, USE_WIN); return OW * Rr, P1
grid = []
for name, src, k, seed in SCEN:
    D, p1d = scen_arrays(src, k, seed)
    qw = np.where(np.isfinite(D) & (D > 0), 1 / D, 0); qw = qw / np.maximum(qw.sum(1, keepdims=True), 1e-9)
    for fam, p in RULES:
        M = mask(fam, p, D, p1d)
        rr = dict(scen=name, k=k, seed=seed, fam=fam, params=json.dumps(p))
        for per, rows in (('train', TR), ('test', TE)):
            for kk, v in metrics(M, rows, D, qw).items(): rr[f'{per}_{kk}'] = v
        for yy in range(2017, 2026):
            mm = metrics(M, Y == yy, D, qw); rr[f'y{yy}'] = mm.get('roi'); rr[f'n{yy}'] = mm.get('n')
        grid.append(rr)
    print('done', name, seed, flush=True)
G_ = pd.DataFrame(grid); G_.to_csv(f'{OUT}/grid.csv', index=False)
G_['seed'] = G_['seed'].fillna(0)
num = [c for c in G_.columns if c.startswith(('train_', 'test_', 'y', 'n')) and G_[c].dtype != object]
agg = G_.groupby(['scen', 'fam', 'params'])[num].mean().reset_index()
agg = agg.join(G_.groupby(['scen', 'fam', 'params'])['test_roi'].min().rename('test_roi_minseed'), on=['scen', 'fam', 'params'])
agg.to_csv(f'{OUT}/grid_seedmean.csv', index=False)
def pick(df, ncol, rcol, nmin):
    d = df[df[ncol] >= nmin]; return d.loc[d[rcol].idxmax()] if len(d) else None
def detail(scen, fam, params):
    """指定ルールを各seedで再計算し、検証期間のブートストラップCIを付ける。"""
    p = json.loads(params); cis = []
    for nm, src, k, seed in SCEN:
        if nm != scen: continue
        D, p1d = scen_arrays(src, k, seed); cis.append(boot_ci(mask(fam, p, D, p1d), TE, seed=0))
    lo = [c[0] for c in cis if c[0] is not None]; hi = [c[1] for c in cis if c[1] is not None]
    return dict(test_ci_boot=[min(lo) if lo else None, max(hi) if hi else None], test_ci_by_seed=cis)
summ = dict(pool=POOL, drift=drift_stats, n_win_drift_races=int(len(wwl)), fixed=[], headline_L1_5=[], rolling=[])
for scen in agg.scen.unique():
    for fam in agg.fam.unique():
        d = agg[(agg.scen == scen) & (agg.fam == fam)]
        b = pick(d, 'train_n', 'train_roi', 3000)
        if b is None: continue
        ty = {yy: b[f'y{yy}'] for yy in TEST_YEARS}
        summ['fixed'].append(dict(scen=scen, fam=fam, params=b.params, train_n=b.train_n, train_roi=b.train_roi,
            test_n=b.test_n, test_roi=b.test_roi, test_roi_minseed=b.test_roi_minseed, test_hit=b.test_hit_rate,
            test_maxdd=b.test_maxdd_yen, test_ae=b.test_ae, test_years_gt1=f"{int(sum(v > 1 for v in ty.values() if v == v))}/{len(TEST_YEARS)}",
            years={yy: (b[f'y{yy}'], b[f'n{yy}']) for yy in range(2017, 2026)}, **detail(scen, fam, b.params)))
    # 見出しルール（1号艇 単勝5倍以上）はパラメータ選択と無関係に必ず出す
    hp = json.dumps(dict(lo=5, hi=1e9)); h = agg[(agg.scen == scen) & (agg.fam == 'L1') & (agg.params == hp)].iloc[0]
    summ['headline_L1_5'].append(dict(scen=scen, train_n=h.train_n, train_roi=h.train_roi, test_n=h.test_n, test_roi=h.test_roi,
        test_roi_minseed=h.test_roi_minseed, test_hit=h.test_hit_rate, test_ae=h.test_ae,
        years={yy: (h[f'y{yy}'], h[f'n{yy}']) for yy in range(2017, 2026)}, **detail(scen, 'L1', hp)))
    for fam in agg.fam.unique():
        d = agg[(agg.scen == scen) & (agg.fam == fam)].copy(); tot_n = 0; tot_ret = 0; picks = []
        for yy in range(2020, 2026):
            tr = list(range(2017, yy))
            n = sum(d[f'n{x}'].fillna(0) for x in tr); ret = sum((d[f'y{x}'].fillna(0) * d[f'n{x}'].fillna(0)) for x in tr)
            d['_n'] = n; d['_r'] = ret / np.maximum(n, 1)
            b = pick(d, '_n', '_r', 430 * len(tr))
            if b is None: continue
            tn = b[f'n{yy}'] or 0; tr_ = (b[f'y{yy}'] or 0) * tn; tot_n += tn; tot_ret += tr_
            picks.append(dict(year=yy, params=b.params, roi=b[f'y{yy}'], n=tn))
        summ['rolling'].append(dict(scen=scen, fam=fam, test_n=tot_n, test_roi=tot_ret / max(tot_n, 1), picks=picks))
json.dump(summ, open(f'{OUT}/summary.json', 'w'), ensure_ascii=False, indent=1, default=float)
pd.set_option('display.width', 250); pd.set_option('display.max_rows', 200)
print(pd.DataFrame(summ['drift']).round(3).to_string())
print(pd.DataFrame([{k: v for k, v in r_.items() if k not in ('years', 'test_ci_by_seed')} for r_ in summ['fixed']]).round(3).to_string())
print(pd.DataFrame([{k: v for k, v in r_.items() if k not in ('years', 'test_ci_by_seed')} for r_ in summ['headline_L1_5']]).round(3).to_string())
print(pd.DataFrame([{k: v for k, v in r_.items() if k != 'picks'} for r_ in summ['rolling']]).round(3).to_string())
print('DONE')
