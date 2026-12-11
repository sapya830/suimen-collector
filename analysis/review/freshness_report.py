"""[指摘3] 60秒前板の鮮度分布・鮮度別回収率・板が取れないレースの偏り（読み取りのみ）。
入力: analysis/wf/board_freshness.parquet, padj_wf.npz（wf_combo の月次WF確率）, boards.npz"""
import os, json
import numpy as np, pandas as pd
ROOT = os.environ.get('SUIMEN_ROOT', '/mnt/c/Users/saqya/suimen-collector'); W = f'{ROOT}/analysis/wf/'
fr = pd.read_parquet(W + 'board_freshness.parquet')
fr['hour'] = fr.close_at.str[:2]; fr['mon'] = fr.race_date.str[:7]
out = {}
# 検証対象と同じ範囲（wf_baseline の boards.npz: 2026-07-13〜12-08、3連単払戻ありのレース）
T = fr[(fr.race_date >= '2026-07-13') & (fr.race_date <= '2026-12-08') & fr.has_pay & fr.close_at.notna()].copy()
T['has60'] = T.fresh_sec.notna()
pc = lambda x: {p: round(float(np.percentile(x, p)), 1) for p in (1, 5, 10, 25, 50, 75, 90, 95, 99)}
out['target_races'] = int(len(T)); out['with_T60_board'] = int(T.has60.sum()); out['missing_rate'] = round(1 - T.has60.mean(), 4)
out['missing_breakdown'] = {'no_snapshot_at_all': int((T.n_snap == 0).sum()), 'snap_only_after_T60': int(((T.n_snap > 0) & ~T.has60).sum())}
out['fresh_sec_pctl'] = pc(T.fresh_sec.dropna())
out['fresh_by_month_median'] = T.groupby('mon').fresh_sec.median().round(1).to_dict()
out['n_snap_pre60_median_by_month'] = T.groupby('mon').n_pre60.median().to_dict()
def miss(by):
    g = T.groupby(by).agg(n=('has60', 'size'), missing=('has60', lambda s: round(1 - s.mean(), 3)), fresh_med=('fresh_sec', 'median'))
    return g[g.n >= 100].sort_values('missing', ascending=False)
for by in ('jcd', 'grade_class', 'hour', 'race_no', 'mon'):
    m = miss(by); out[f'by_{by}'] = m.round(3).reset_index().to_dict('records')
# 鮮度別の回収率（paper と同じルール: cap30・EV>1.0、wf_combo の月次WF確率）と市場全買い(<30倍)
z = np.load(W + 'padj_wf.npz', allow_pickle=True)
ri, ci, padj, rid, O, win, amt, dates = z['ri'], z['ci'], z['padj'], z['rid'], z['O'], z['win'], z['amt'], z['dates']
f = T.set_index('race_id').reindex(rid)
fs = f.fresh_sec.to_numpy(); jcd = f.jcd.to_numpy()
ok = ~np.isnan(padj); od = O[ri, ci]; hit = (win[ri] == ci)
buckets = [(60, 70), (70, 80), (80, 100), (100, 150), (150, 1e9)]
def boot(R, S, rr, B=1000):
    g = pd.DataFrame({'r': rr, 'R': R, 'S': S}).groupby('r').sum(); n = len(g)
    if n < 5: return [None, None]
    rng = np.random.default_rng(0); j = rng.integers(0, n, (B, n))
    v = g.R.to_numpy()[j].sum(1) / g.S.to_numpy()[j].sum(1); return [round(float(np.percentile(v, 2.5)), 3), round(float(np.percentile(v, 97.5)), 3)]
rows = []
for name, sel in (('paper_rule_cap30_ev1.0', ok & (padj * od > 1.0) & (od < 30)), ('market_all_lt30', (od < 30))):
    for lo, hi in buckets:
        s = sel & (fs[ri] >= lo) & (fs[ri] < hi)
        if dates is not None: s &= np.array([d >= '2026-09-01' for d in dates])[ri] if name.startswith('paper') else s
        R = np.where(hit[s], amt[ri[s]], 0.); S = np.full(s.sum(), 100.)
        rows.append(dict(rule=name, fresh=f'{lo}-{hi if hi < 1e9 else "inf"}s', bets=int(s.sum()), races=int(len(set(ri[s]))),
                         roi=round(float(R.sum() / S.sum()), 4) if s.sum() else None, ci95=boot(R, S, ri[s]) if s.sum() else None))
out['roi_by_freshness'] = rows
# 鮮度と場・時間帯の相関（中央値の差）
out['fresh_med_by_jcd'] = T.groupby('jcd').fresh_sec.median().round(1).to_dict()
out['fresh_med_by_hour'] = T.groupby('hour').fresh_sec.median().round(1).to_dict()
json.dump(out, open(W + 'board_freshness_report.json', 'w'), ensure_ascii=False, indent=1, default=str)
print(json.dumps({k: v for k, v in out.items() if not k.startswith(('by_', 'fresh_med_by'))}, ensure_ascii=False, indent=1, default=str))
for by in ('grade_class', 'hour'):
    print(by, pd.DataFrame(out[f'by_{by}']).to_string())
print('jcd top', pd.DataFrame(out['by_jcd']).head(8).to_string())
