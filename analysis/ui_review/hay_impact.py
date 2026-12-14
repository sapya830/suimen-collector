# 読み取りのみ：早見の修正で表示用・paper用モデルの1着確率がどれだけ動くか（12/9〜12/13、全場）
import sys, time, json, pickle, sqlite3, numpy as np, pandas as pd, lightgbm as lgb
from datetime import date, timedelta
S = sys.argv[1]
sys.path.insert(0, '.'); sys.path.insert(0, S + '/pk')
import ml.features as F
from ml.predict import load_model
from collector.download import fetch_text
import ph.parse_b as PN
c = sqlite3.connect('file:suimen.db?mode=ro', uri=True, timeout=60); c.row_factory = sqlite3.Row
c.execute('PRAGMA busy_timeout=60000')
D0, D1 = date(2026, 12, 9), date(2026, 12, 13)
fix = {}
d = D0
while d <= D1:
    for v in PN.parse_b_bytes(fetch_text('B', d)):
        for r in v.races:
            for e in r.entries: fix[(d.isoformat(), v.jcd, r.race_no, e.lane)] = e.hayami
    d += timedelta(days=1); time.sleep(1)
meta = {r['id']: (r['race_date'], r['jcd'], r['race_no']) for r in c.execute("SELECT id, race_date, jcd, race_no FROM race WHERE race_date BETWEEN ? AND ?", (D0.isoformat(), D1.isoformat()))}
ids = list(meta)
orig = pd.read_sql_query
STAT = {'rows': 0, 'changed': 0}
def patched(sql, conn, params=()):
    df = orig(sql, conn, params=params)
    if MODE == 'fix' and 'hayami' in df.columns:
        new = [fix.get(meta.get(rid, ('', 0, 0)) + (ln,), h) for rid, ln, h in zip(df['race_id'], df['lane'], df['hayami'])]
        STAT['rows'] += len(df); STAT['changed'] += int(sum(1 for a, b in zip(df['hayami'], new) if not (pd.isna(a) and b is None) and a != b))
        df['hayami'] = pd.array(new, dtype='Float64').astype(float)
    return df
F.pd.read_sql_query = patched
pm = json.load(open('ml/models/paper/meta.json', encoding='utf-8'))['pre']['features']
pb = lgb.Booster(model_file='ml/models/paper/pre.txt'); piso = pickle.load(open('ml/models/paper/pre_iso.pkl', 'rb'))
res = {}
for MODE in ('asis', 'fix'):
    parts = []
    for i in range(0, len(ids), 300):
        df = F.build_features(c, stage='pre', require_result=False, race_ids=ids[i:i+300])
        if df.empty: continue
        X = df.reindex(columns=pm).apply(pd.to_numeric, errors='coerce').astype(float)
        df['pp'] = piso.predict(pb.predict(X))
        m, iso, feats = load_model('pre')
        for f in feats:
            if f not in df.columns: df[f] = np.nan
        df['pd'] = np.clip(iso.predict(m.predict(df[feats])), 1e-6, None)
        parts.append(df[['race_id', 'lane', 'is_win', 'pp', 'pd']])
    d = pd.concat(parts)
    for k in ('pp', 'pd'): d[k] = d[k] / d.groupby('race_id')[k].transform('sum')
    res[MODE] = d.set_index(['race_id', 'lane'])
a, b = res['asis'], res['fix']
j = a.join(b[['pp', 'pd']], rsuffix='_f')
out = {'races': int(j.index.get_level_values(0).nunique()), 'hayami_rows_changed': STAT['changed'], 'rows': STAT['rows']}
for k, name in (('pp', 'paper_pre'), ('pd', 'display_pre')):
    dp = (j[k] - j[k + '_f']).abs()
    t_a = j[k].groupby(level=0).idxmax().map(lambda x: x[1]); t_b = j[k + '_f'].groupby(level=0).idxmax().map(lambda x: x[1])
    w = j[j['is_win'] == 1]
    ra, rb = -np.log(w[k].values), -np.log(w[k + '_f'].values); diff = ra - rb
    rng = np.random.default_rng(0); n = len(diff); bs = [diff[rng.integers(0, n, n)].mean() for _ in range(2000)]
    out[name] = {'mean_abs_dp': round(float(dp.mean()), 4), 'p95_abs_dp': round(float(dp.quantile(.95)), 4), 'max_abs_dp': round(float(dp.max()), 4),
                 'top1_changed': round(float((t_a != t_b).mean()), 4), 'n_res': int(n),
                 'logloss_asis': round(float(ra.mean()), 4), 'logloss_fix': round(float(rb.mean()), 4),
                 'diff_ci95': [round(float(np.percentile(bs, 2.5)), 4), round(float(np.percentile(bs, 97.5)), 4)]}
print(json.dumps(out, ensure_ascii=False))
json.dump(out, open(S + '/hay_impact.json', 'w'), ensure_ascii=False, indent=1)
