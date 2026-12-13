"""本番(suimen.db)でも同じ列が作れる特徴だけの万舟分類モデル（案2の移植版）。
stage=pre : 出走表のみ（展示前） / stage=post : 出走表＋展示
1) 2021〜2025 のウォークフォワード（Y-2以前学習、Y-1早期打切り、Y評価）
2) 2017〜2025 全体で学習した最終モデルを ml/models_manshu/ に保存（本番モデル ml/models/ とは別）
"""
import numpy as np, lightgbm as lgb, json, gc, os
ROOT = '/mnt/c/Users/saqya/suimen-collector/'; OD = ROOT + 'analysis/archive/resid_data/'; OUT = ROOT + 'analysis/manshu_ai/'
MD = ROOT + 'ml/models_manshu/'; os.makedirs(MD, exist_ok=True)
def P(*a): print(*a, flush=True)
FEAT = open(OD + 'feat.txt').read().split('\n'); fi = {f: i for i, f in enumerate(FEAT)}
Z = {k: [] for k in ['X', 'd', 'ok', 'P3']}
for yy in range(2017, 2026):
    z = np.load(OD + f'y{yy}.npz')
    for k in Z: Z[k].append(z[k])
Z = {k: np.concatenate(v) for k, v in Z.items()}
N = len(Z['d']); X = Z['X'].reshape(N, 6, -1); d = Z['d']; ok = Z['ok'] & (Z['P3'].max(1) > 0); Y = (Z['P3'].max(1) >= 10000).astype('int8')
del Z; gc.collect(); year = d // 10000

from manshu_feats import race_features, LANE_PRE, LANE_POST
def arc(stage):
    lane = {f: X[:, :, fi[f]] for f in (LANE_POST if stage == 'post' else LANE_PRE)}
    race = {f: X[:, 0, fi[f]] for f in ['jcd', 'race_no', 'kyori', 'mei', 'pre_wind', 'pre_wave', 'women']}
    return race_features(race, lane, stage)
prm = dict(objective='binary', learning_rate=0.03, num_leaves=31, min_data_in_leaf=300, feature_fraction=0.7, bagging_fraction=0.8, bagging_freq=1, lambda_l2=10, verbose=-1, num_threads=4, max_bin=63)
def ll(p, y): p = np.clip(p, 1e-6, 1 - 1e-6); return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())
def auc(p, y):
    o = np.argsort(p); r = np.empty(len(p)); r[o] = np.arange(1, len(p) + 1); n1 = y.sum(); n0 = len(y) - n1
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))
import sys
STAGES = sys.argv[1:] or ['pre', 'post']
RP = OUT + 'portable_result.json'
res = json.load(open(RP)) if os.path.exists(RP) else {}
for stage in STAGES:
    XX, F = arc(stage); pred = np.full(N, np.nan); its = []
    for ty in range(2021, 2026):
        tr = ok & (year <= ty - 2); va = ok & (year == ty - 1); te = ok & (year == ty)
        b = lgb.train(prm, lgb.Dataset(XX[tr], Y[tr], feature_name=F, categorical_feature=['jcd']), 3000,
                      valid_sets=[lgb.Dataset(XX[va], Y[va], feature_name=F, categorical_feature=['jcd'])], callbacks=[lgb.early_stopping(100, verbose=False)])
        its.append(b.best_iteration); pred[te] = b.predict(XX[te]); p = pred[te]; yt = Y[te]
        res[f'{stage}_{ty}'] = {'races': int(te.sum()), 'base': float(yt.mean()), 'mean_pred': float(p.mean()), 'logloss': ll(p, yt),
                               'll_const': ll(np.full(len(yt), Y[tr | va].mean()), yt), 'auc': auc(p, yt), 'iter': b.best_iteration}
        P(stage, ty, json.dumps(res[f'{stage}_{ty}']))
    te = ok & (year >= 2021); p = pred[te]; yt = Y[te]; cal = []
    for lo, hi in [(0, .1), (.1, .13), (.13, .16), (.16, .19), (.19, .22), (.22, .26), (.26, .3), (.3, .4), (.4, 1.01)]:
        m = (p >= lo) & (p < hi)
        if m.sum(): cal.append([lo, hi, int(m.sum()), round(float(p[m].mean()), 4), round(float(yt[m].mean()), 4)])
    res[f'{stage}_calib'] = cal; P(stage, 'calib', cal)
    n_it = int(np.median(its) * 1.1)
    allm = ok
    b = lgb.train(prm, lgb.Dataset(XX[allm], Y[allm], feature_name=F, categorical_feature=['jcd']), n_it)
    b.save_model(MD + f'manshu_{stage}.txt')
    imp = sorted(zip(F, b.feature_importance('gain')), key=lambda x: -x[1])
    json.dump({'features': F, 'trained_on': '2017-03..2025-11 archive', 'n_iter': n_it, 'base_rate': float(Y[allm].mean()),
               'importance': [(f, round(float(g))) for f, g in imp[:30]]}, open(MD + f'manshu_{stage}.json', 'w'), ensure_ascii=False, indent=1)
    P(stage, 'saved iter', n_it, imp[:15]); del XX; gc.collect()
    json.dump(res, open(RP, 'w'), ensure_ascii=False, indent=1)
P('DONE')
