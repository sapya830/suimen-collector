"""AI万舟率のウォークフォワード検証（表示用。購入ルールではない）。
データ: analysis/archive/resid_data/y2017..2025.npz（resid_prep.py 作成、2017-03〜2025-11）
ラベル: 3連単払戻 >= 10000円
モデル:
  M0  市場     : 3連単オッズ(ほぼ確定)の逆数を正規化し、100倍以上の目の確率を合計
  M1  案1      : オッズ不使用の1着確率モデル→Harvilleで120通り→100倍以上の目の確率を合計
  M2n 案2(無)  : 万舟かどうかを直接当てる分類（出走表・展示・気象。オッズ不使用）
  M2m 案2(有)  : M2n + オッズ由来の特徴（M0、割れ具合、1号艇単勝など）
検証: テスト年Yごとに Y-2年以前で学習、Y-1年で早期打切り、Y年で評価（2021〜2025）
出力: analysis/manshu_ai/wf_result.json, wf_calib.csv, wf_preds.npz
"""
import numpy as np, lightgbm as lgb, json, gc, sys, os
ROOT = '/mnt/c/Users/saqya/suimen-collector/'; OD = ROOT + 'analysis/archive/resid_data/'; OUT = ROOT + 'analysis/manshu_ai/'
def P(*a): print(*a, flush=True)
FEAT = open(OD + 'feat.txt').read().split('\n'); fi = {f: i for i, f in enumerate(FEAT)}
Z = {k: [] for k in ['X', 'd', 'ok', 'O3', 'P3', 'QW', 'y']}
for yy in range(2017, 2026):
    z = np.load(OD + f'y{yy}.npz')
    for k in Z: Z[k].append(z[k])
Z = {k: np.concatenate(v) for k, v in Z.items()}
N = len(Z['d']); X = Z['X'].reshape(N, 6, -1); d = Z['d']; ok = Z['ok']; O3 = Z['O3']; P3 = Z['P3']; QW = Z['QW'].astype('float64'); yb = Z['y'].reshape(N, 6)
del Z; gc.collect()
year = d // 10000
Y = (P3.max(1) >= 10000).astype('int8')
O3f = np.where(np.isfinite(O3), O3, 1000.0)   # NaN=欠損 or 999.9倍超 → 1000倍扱い
big = O3f >= 100
q3 = 1 / O3f; q3 = q3 / q3.sum(1, keepdims=True)
M0 = (q3 * big).sum(1)
COMBO3 = [(a, b, c) for a in range(6) for b in range(6) for c in range(6) if len({a, b, c}) == 3]
def harv(p):
    out = np.empty((p.shape[0], 120))
    for j, (a, b, c) in enumerate(COMBO3): out[:, j] = p[:, a] * p[:, b] / (1 - p[:, a]) * p[:, c] / (1 - p[:, a] - p[:, b])
    return out
# 案2 のレース特徴
RACE = ['jcd', 'race_no', 'kyori', 'nichime', 'grade_code', 'pre_wind', 'pre_wind_dir', 'pre_wave', 'pre_tenki', 'tide_cm', 'tide_slope', 'mei', 'a1cnt', 'women']
LANE = ['g', 'nat_win', 'nat2', 'loc_win', 'k_win', 'k_index', 'motor2', 'avg_st', 'f_cnt', 'cc_win', 'cc_top3', 'cc_st', 'tenji_time_rel', 'tenji_st', 'tenji_rank', 'course', 'age', 'weight']
cols, F = [], []
for f in RACE: cols.append(X[:, 0, fi[f]]); F.append(f)
for l in range(6):
    for f in LANE: cols.append(X[:, l, fi[f]]); F.append(f'L{l+1}_{f}')
for f in ['nat_win', 'k_win', 'motor2', 'tenji_time']:
    v = X[:, :, fi[f]]; cols += [np.nanstd(v, 1), np.nanmax(v, 1) - v[:, 0]]; F += [f'{f}_sd', f'{f}_max_minus_L1']
XN = np.stack(cols, 1).astype('float32')
srt = np.sort(q3, 1)[:, ::-1]
ent = -(q3 * np.log(q3)).sum(1)
mk = [M0, ent, srt[:, 0], srt[:, :5].sum(1), big.sum(1), QW[:, 0], QW.max(1), -(QW * np.log(np.clip(QW, 1e-9, 1))).sum(1)]
FM = ['M0', 'ent3', 'top1_q', 'top5_q', 'n_100x', 'q_win_L1', 'q_win_max', 'ent_win']
XM = np.concatenate([XN, np.stack(mk, 1).astype('float32')], 1); FMALL = F + FM
# 案1 用の艇単位特徴（オッズ不使用）
X[:, :, fi['logit_q']] = np.nan   # 案1はオッズ不使用（コピーを避けて列を空にする）
BF = FEAT; XB = X
prmB = dict(objective='binary', learning_rate=0.05, num_leaves=31, min_data_in_leaf=500, feature_fraction=0.7, bagging_fraction=0.8, bagging_freq=1, lambda_l2=10, verbose=-1, num_threads=4, max_bin=63)
prmR = dict(objective='binary', learning_rate=0.03, num_leaves=31, min_data_in_leaf=300, feature_fraction=0.7, bagging_fraction=0.8, bagging_freq=1, lambda_l2=10, verbose=-1, num_threads=4, max_bin=63)
def ll(p, y): p = np.clip(p, 1e-6, 1 - 1e-6); return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())
def auc(p, y):
    o = np.argsort(p); r = np.empty(len(p)); r[o] = np.arange(1, len(p) + 1); n1 = y.sum(); n0 = len(y) - n1
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))
PRED = {k: np.full(N, np.nan, 'float32') for k in ['M0', 'M1', 'M2n', 'M2m']}
PRED['M0'][:] = M0
res = {}
for ty in range(2021, 2026):
    tr = ok & (year <= ty - 2); va = ok & (year == ty - 1); te = ok & (year == ty)
    # 案1
    def bds(m): return lgb.Dataset(XB[m].reshape(-1, len(BF)), yb[m].reshape(-1), feature_name=BF, categorical_feature=['jcd'], free_raw_data=True)
    b = lgb.train(prmB, bds(tr), 1500, valid_sets=[bds(va)], callbacks=[lgb.early_stopping(50, verbose=False)])
    raw = b.predict(XB[te].reshape(-1, len(BF)), raw_score=True).reshape(-1, 6)
    pw = np.exp(raw - raw.max(1, keepdims=True)); pw = pw / pw.sum(1, keepdims=True)   # softmax(logit) でレース内正規化
    PRED['M1'][te] = (harv(pw) * big[te]).sum(1)
    del b; gc.collect()
    # 案2
    for nm, XX, FF in [('M2n', XN, F), ('M2m', XM, FMALL)]:
        r = lgb.train(prmR, lgb.Dataset(XX[tr], Y[tr], feature_name=FF, categorical_feature=['jcd']), 3000,
                      valid_sets=[lgb.Dataset(XX[va], Y[va], feature_name=FF, categorical_feature=['jcd'])], callbacks=[lgb.early_stopping(100, verbose=False)])
        PRED[nm][te] = r.predict(XX[te])
        if ty == 2025:
            imp = sorted(zip(FF, r.feature_importance('gain')), key=lambda x: -x[1])[:20]
            res[f'importance_{nm}'] = [(f, round(float(g))) for f, g in imp]
    yt = Y[te]; res[ty] = {'races': int(te.sum()), 'base_rate': float(yt.mean()), 'll_const': ll(np.full(len(yt), Y[tr | va].mean()), yt)}
    for k in PRED:
        p = PRED[k][te].astype('float64')
        res[ty][k] = {'mean_pred': float(p.mean()), 'logloss': ll(p, yt), 'brier': float(((p - yt) ** 2).mean()), 'auc': auc(p, yt)}
    P(ty, json.dumps(res[ty], ensure_ascii=False))
# 較正表（2021-2025 まとめ）
te = ok & (year >= 2021); yt = Y[te]; rows = ['model,bin_lo,bin_hi,races,mean_pred,actual']
for k in PRED:
    p = PRED[k][te]
    for lo, hi in [(0, .05), (.05, .1), (.1, .15), (.15, .2), (.2, .25), (.25, .3), (.3, .4), (.4, .5), (.5, .7), (.7, 1.01)]:
        m = (p >= lo) & (p < hi)
        if m.sum(): rows.append(f'{k},{lo},{hi},{int(m.sum())},{p[m].mean():.4f},{yt[m].mean():.4f}')
open(OUT + 'wf_calib.csv', 'w').write('\n'.join(rows)); P('\n'.join(rows))
json.dump(res, open(OUT + 'wf_result.json', 'w'), ensure_ascii=False, indent=1)
np.savez_compressed(OUT + 'wf_preds.npz', d=d, ok=ok, Y=Y, **PRED)
P('DONE')
