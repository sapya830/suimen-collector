# 読み取りのみ：芦屋・福岡の boat_top2 列ずれが表示用モデルに与える影響（現状値 vs 欠損扱い）
import sys, json, sqlite3, numpy as np
sys.path.insert(0, '.')
import ml.features as F
from ml.predict import load_model
conn = sqlite3.connect('file:suimen.db?mode=ro', uri=True, timeout=60)
conn.row_factory = sqlite3.Row
conn.execute('PRAGMA busy_timeout=60000')
ORIG = F._BASE_SQL
FIX = ORIG.replace('pe.boat_top2,', "CASE WHEN pe.boat_no IS NULL OR pe.boat_top2 > 100 THEN NULL ELSE pe.boat_top2 END AS boat_top2,", 1)
assert FIX != ORIG
ids = [r[0] for r in conn.execute("""SELECT r.id FROM race r WHERE r.jcd IN (21,22) AND r.race_date BETWEEN '2026-10-01' AND '2026-12-13'
   AND EXISTS(SELECT 1 FROM program_entry pe WHERE pe.race_id=r.id AND pe.boat_no IS NULL)""")]
print('races', len(ids), flush=True)
out = {}
for stage in ('pre', 'post'):
    model, iso, feats = load_model(stage)
    res = {}
    for name, sql in (('asis', ORIG), ('nan', FIX)):
        F._BASE_SQL = sql
        parts = []
        for i in range(0, len(ids), 150):
            df = F.build_features(conn, stage=stage, require_result=True, race_ids=ids[i:i+150])
            if df.empty: continue
            for f in feats:
                if f not in df.columns: df[f] = np.nan
            df['p'] = np.clip(iso.predict(model.predict(df[feats])), 1e-6, None)
            parts.append(df[['race_id', 'lane', 'p', 'is_win']])
        import pandas as pd
        d = pd.concat(parts)
        d['p'] = d['p'] / d.groupby('race_id')['p'].transform('sum')
        res[name] = d.set_index(['race_id', 'lane'])
    F._BASE_SQL = ORIG
    a, b = res['asis'], res['nan']
    j = a.join(b, lsuffix='_a', rsuffix='_b', how='inner')
    w = j[j['is_win_a'] == 1]
    ra = -np.log(w['p_a'].values); rb = -np.log(w['p_b'].values)
    rid = w.index.get_level_values(0).values
    n = len(w)
    top_a = j['p_a'].groupby(level=0).idxmax().map(lambda x: x[1])
    top_b = j['p_b'].groupby(level=0).idxmax().map(lambda x: x[1])
    winner = w.reset_index().set_index('race_id')['lane']
    hit_a = (top_a.loc[winner.index] == winner).mean(); hit_b = (top_b.loc[winner.index] == winner).mean()
    diff = ra - rb
    rng = np.random.default_rng(0); bs = [diff[rng.integers(0, n, n)].mean() for _ in range(2000)]
    out[stage] = {'n_races': int(n), 'logloss_asis': round(float(ra.mean()), 4), 'logloss_nan': round(float(rb.mean()), 4),
                  'diff_asis_minus_nan': round(float(diff.mean()), 4), 'diff_ci95': [round(float(np.percentile(bs, 2.5)), 4), round(float(np.percentile(bs, 97.5)), 4)],
                  'top1_hit_asis': round(float(hit_a), 4), 'top1_hit_nan': round(float(hit_b), 4),
                  'top1_changed': round(float((top_a != top_b).mean()), 4),
                  'mean_abs_dp': round(float((j['p_a'] - j['p_b']).abs().mean()), 4),
                  'max_abs_dp': round(float((j['p_a'] - j['p_b']).abs().max()), 4)}
    print(stage, out[stage], flush=True)
json.dump(out, open(sys.argv[1], 'w'), ensure_ascii=False, indent=1)
