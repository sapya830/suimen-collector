"""直近成績・節間成績・モーター実績（form.npz）を BASE+舟券太郎 に足した長期WF。wf_funaken_long.py と同じ設定。
元: 項目2: 舟券太郎特徴量（隣艇展示差・ブロッカー・選手別/選手×コース残差）の長期ウォークフォワード。
アーカイブ由来 resid_data/y{yy}.npz＋f{yy}.npz（選手別統計は前年までのデータで作成済み＝先読みなし）。
年次の拡張窓：検証年 Y=2021..2025 について、学習=2017..Y-1。市場の1着確率(logit_q)を初期値にした補正モデル（ablate_funaken.py と同じ設定）。
オッズは確定オッズ（後知恵）：3連単は回収率から5ポイント引いて判定、単勝は参考値。"""
import numpy as np, lightgbm as lgb, gc, json, sys
OD = '/mnt/c/Users/saqya/suimen-collector/analysis/archive/resid_data/'
import os
OUTF = os.path.expanduser('~/fb/form_out/wf_form_long.json')
FZ = np.load(os.path.expanduser('~/fb/form_out/form.npz'))
FF = ['r10_rank','r10_n','r10_st','r20_res','r20_n','s_rank','s_n','s_res','s_top2','m30_res','m30_n','m30_rank']
fk = FZ['race_key'].astype('int64')*10+FZ['lane'].astype('int64'); fo = np.argsort(fk); fk = fk[fo]; FM = np.stack([FZ[c].astype('float32') for c in FF],1)[fo]; del FZ
def P(*a): print(*a, flush=True)
FEAT = open(OD + 'feat.txt').read().split('\n'); NEW = open(OD + 'feat_new.txt').read().split('\n'); ALLF = FEAT + NEW + FF + ['r10_rank_rel','m30_rank_rel']
YEARS = list(range(2017, 2026)); TEST = [2024, 2025]
Xs, ys, ds, oks, OWs, PWs, QWs = [], [], [], [], [], [], []
for yy in YEARS:
    z = np.load(OD + f'y{yy}.npz'); f = np.load(OD + f'f{yy}.npz')
    rk = np.repeat(z['race_key'].astype('int64'),6)*10+np.tile(np.arange(1,7),len(z['race_key'])); ix = np.clip(np.searchsorted(fk,rk),0,len(fk)-1); hit = fk[ix]==rk
    Fm = np.where(hit[:,None], FM[ix], np.nan).astype('float32'); P(yy,'form match',round(float(hit.mean()),4))
    rel = [Fm[:,FF.index(c)].reshape(-1,6) for c in ('r10_rank','m30_rank')]; rel = np.stack([(r-np.nanmean(r,1,keepdims=True)).reshape(-1) for r in rel],1).astype('float32')
    Xs.append(np.concatenate([z['X'], f['X'], Fm, rel], 1).astype('float32')); ys.append(z['y']); ds.append(z['d']); oks.append(z['ok'])
    OWs.append(z['OW']); PWs.append(z['PW']); QWs.append(z['QW']); del z, f; gc.collect()
X = np.concatenate(Xs); del Xs; gc.collect()
y = np.concatenate(ys).astype('float32'); d = np.concatenate(ds); ok = np.concatenate(oks)
OW = np.concatenate(OWs); PW = np.concatenate(PWs); QW = np.concatenate(QWs).astype('float64'); del ys, ds, oks, OWs, PWs, QWs
yr = d // 10000; P('rows', X.shape, 'races', len(d), 'MB', X.nbytes // 2**20)
init = X[:, ALLF.index('logit_q')].astype('float64')
BASE = [c for c in FEAT if c != 'logit_q']
GN = ['t_in', 't_out', 'alert_in', 'alert_out', 'alert_both', 'beat_in', 'beat_all', 'sum_in']
GB = ['in_tst', 'in_ast', 'in_tst_diff', 'blocker']
GR = ['r_res', 'r_n', 'r_res_tk', 'r_n_tk', 'r_res_al', 'r_n_al', 'r_res_cc', 'r_n_cc', 'r_react']
GF = FF + ['r10_rank_rel','m30_rank_rel']
VARS = {'BASE+舟券太郎全部+直近成績': BASE + GN + GB + GR + GF}
COMBO3 = [(a, b, c) for a in range(6) for b in range(6) for c in range(6) if len({a, b, c}) == 3]
def harv(p):
    out = np.empty((p.shape[0], 120))
    for j, (a, b, c) in enumerate(COMBO3): out[:, j] = p[:, a] * p[:, b] / (1 - p[:, a]) * p[:, c] / (1 - p[:, a] - p[:, b])
    return out
def mdd(order_key, pnl):
    cum = np.cumsum(pnl[np.argsort(order_key, kind='stable')]); return int((np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]).max())
seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
res = {}
try: res = json.load(open(OUTF))
except Exception: pass
for name, cols in VARS.items():
    idx = [ALLF.index(c) for c in cols]
    for Y in TEST:
        key = f'{name}|{Y}|s{seed}'
        if key in res: continue
        trr = np.repeat(ok & (yr < Y), 6); n_tr = int(np.where(np.repeat(yr < Y, 6))[0].max()) + 1
        Xt = X[:n_tr][:, idx]; w = trr[:n_tr].astype('float32')
        ds_ = lgb.Dataset(Xt, y[:n_tr], weight=w, init_score=init[:n_tr], free_raw_data=True, feature_name=cols, categorical_feature=['jcd'])
        b = lgb.train(dict(objective='binary', learning_rate=0.05, num_leaves=31, min_data_in_leaf=1000, feature_fraction=0.8, bagging_fraction=0.8,
                           bagging_freq=1, lambda_l2=10, verbose=-1, num_threads=3, max_bin=63, seed=seed), ds_, 500)
        del ds_, Xt, w; gc.collect()
        m = ok & (yr == Y); vi = np.where(m)[0]; vb = np.repeat(m, 6)
        p = 1 / (1 + np.exp(-(b.predict(X[vb][:, idx], raw_score=True) + init[vb]))); p = p.reshape(-1, 6); p /= p.sum(1, keepdims=True)
        win = np.argmax(PW[vi] > 0, 1); qv = QW[vi]
        out = {'races': int(len(vi)), 'll_mkt': round(float(-np.log(qv[np.arange(len(vi)), win]).mean()), 5), 'll': round(float(-np.log(np.clip(p[np.arange(len(vi)), win], 1e-9, 1)).mean()), 5)}
        ow = OW[vi].astype('float64'); pw = PW[vi].astype('float64'); ev = p * ow; dd = np.repeat(d[vi][:, None], 6, 1)
        for th in [1.0, 1.1, 1.2]:
            s = (ow >= 1.5) & (ow < 30) & (ev >= th)
            out[f'win_ev{th}'] = {'bets': int(s.sum()), 'roi': round(float(pw[s].sum() / 100 / max(s.sum(), 1)), 4), 'hit': round(float((pw[s] > 0).mean()), 4) if s.sum() else None,
                                  'inv_odds': round(float((1 / ow[s]).mean()), 4) if s.sum() else None, 'mkt_p': round(float(qv[s].mean()), 4) if s.sum() else None,
                                  'model_p': round(float(p[s].mean()), 4) if s.sum() else None, 'mdd': mdd(dd[s], np.where(pw[s] > 0, pw[s], 0) - 100)}
        z = np.load(OD + f'y{Y}.npz'); o3 = z['O3'][z['ok']].astype('float64'); p3 = z['P3'][z['ok']].astype('float64'); del z
        q3 = np.where(np.isfinite(o3) & (o3 > 0), 1 / np.where(np.isfinite(o3) & (o3 > 0), o3, 1), 0); q3 = q3 / q3.sum(1, keepdims=True)
        p3m = q3 * harv(p) / np.maximum(harv(qv), 1e-12); p3m /= p3m.sum(1, keepdims=True); ev3 = p3m * o3; d3 = np.repeat(d[vi][:, None], 120, 1)
        for lo, hi, th in [(1, 30, 1.0), (1, 30, 1.1), (3, 30, 1.1), (3, 30, 1.3), (30, 100, 1.3)]:
            s = (o3 >= lo) & (o3 < hi) & (ev3 >= th)
            out[f'3t_{lo}-{hi}_ev{th}'] = {'bets': int(s.sum()), 'roi': round(float(p3[s].sum() / 100 / max(s.sum(), 1)), 4), 'hit': round(float((p3[s] > 0).mean()), 4) if s.sum() else None,
                                           'inv_odds': round(float((1 / o3[s]).mean()), 4) if s.sum() else None, 'mkt_p': round(float(q3[s].mean()), 4) if s.sum() else None,
                                           'model_p': round(float(p3m[s].mean()), 4) if s.sum() else None, 'mdd': mdd(d3[s], np.where(p3[s] > 0, p3[s], 0) - 100)}
        if name != 'BASE':
            g = dict(zip(cols, b.feature_importance('gain'))); tot = sum(g.values()); out['imp_new_share'] = round(sum(g[c] for c in GN + GB + GR) / tot, 4); out['imp_form_share'] = round(sum(g[c] for c in GF) / tot, 4); out['imp_form'] = {c: round(g[c]/tot,4) for c in GF}
        res[key] = out; json.dump(res, open(OUTF, 'w'), ensure_ascii=False, indent=1)
        P(key, out['ll_mkt'], out['ll'], 'win1.1', out['win_ev1.1']['bets'], out['win_ev1.1']['roi'], '3t30', out['3t_1-30_ev1.0']['bets'], out['3t_1-30_ev1.0']['roi'])
        del o3, p3, q3, p3m, ev3, d3, p, b; gc.collect()
P('DONE')
