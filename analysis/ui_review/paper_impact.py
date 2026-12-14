# 読み取りのみ：パーサ修正で paper 用 pre モデルの1着確率が芦屋・福岡でどれだけ動くか（12/9〜12/14）
import sys, time, json, pickle, sqlite3, numpy as np, pandas as pd, lightgbm as lgb
from datetime import date, timedelta
S = sys.argv[1]
sys.path.insert(0, '.'); sys.path.insert(0, S + '/pk')
import ml.features as F
from collector.download import fetch_text
import pnew.parse_b as PN
c = sqlite3.connect('file:suimen.db?mode=ro', uri=True, timeout=60); c.row_factory = sqlite3.Row
c.execute('PRAGMA busy_timeout=60000')
fix = {}
for k in range(6):
    d = date(2026, 12, 9) + timedelta(days=k)
    for v in PN.parse_b_bytes(fetch_text('B', d)):
        if v.jcd in (21, 22):
            for r in v.races:
                for e in r.entries:
                    fix[(d.isoformat(), v.jcd, r.race_no, e.lane)] = (e.motor_top2, e.boat_no, e.boat_top2)
    time.sleep(1)
meta = {r['id']: (r['race_date'], r['jcd'], r['race_no']) for r in c.execute("SELECT id, race_date, jcd, race_no FROM race WHERE jcd IN (21,22) AND race_date BETWEEN '2026-12-09' AND '2026-12-14'")}
ids = list(meta)
orig = pd.read_sql_query
def patched(sql, conn, params=()):
    df = orig(sql, conn, params=params)
    if MODE == 'fix' and 'boat_top2' in df.columns:
        for i, row in df.iterrows():
            m = meta.get(row['race_id'])
            if m and (m + (row['lane'],)) in fix:
                mt, bn, bt = fix[m + (row['lane'],)]
                df.at[i, 'motor_top2'] = mt; df.at[i, 'boat_no'] = bn; df.at[i, 'boat_top2'] = bt
    return df
F.pd.read_sql_query = patched
mm = json.load(open('ml/models/paper/meta.json', encoding='utf-8'))['pre']['features']
bst = lgb.Booster(model_file='ml/models/paper/pre.txt'); iso = pickle.load(open('ml/models/paper/pre_iso.pkl', 'rb'))
out = {}
for MODE in ('asis', 'fix'):
    df = F.build_features(c, stage='pre', require_result=False, race_ids=ids).sort_values(['race_id', 'lane'])
    X = df.reindex(columns=mm).apply(pd.to_numeric, errors='coerce').astype(float)
    p = iso.predict(bst.predict(X)); df['p'] = p; df['p'] = df['p'] / df.groupby('race_id')['p'].transform('sum')
    out[MODE] = df.set_index(['race_id', 'lane'])['p']
j = pd.concat(out, axis=1).dropna()
dp = (j['asis'] - j['fix']).abs()
t1 = j.groupby(level=0).agg(lambda s: s.idxmax()[1])
print(json.dumps({'races': int(j.index.get_level_values(0).nunique()), 'fixed_rows': len(fix),
  'mean_abs_dp': round(float(dp.mean()), 4), 'p95_abs_dp': round(float(dp.quantile(.95)), 4), 'max_abs_dp': round(float(dp.max()), 4),
  'top1_changed': round(float((t1['asis'] != t1['fix']).mean()), 4)}))
pd_ = c.execute("SELECT r.jcd IN (21,22), COUNT(*) FROM paper_decisions d JOIN race r ON r.id=d.race_id GROUP BY 1").fetchall()
pb = c.execute("SELECT r.jcd IN (21,22), COUNT(*) FROM paper_bets b JOIN race r ON r.id=b.race_id GROUP BY 1").fetchall()
tq = c.execute("SELECT r.jcd IN (21,22), COUNT(*) FROM paper_tmq_bets b JOIN race r ON r.id=b.race_id GROUP BY 1").fetchall()
print('paper_decisions', [tuple(x) for x in pd_], 'paper_bets', [tuple(x) for x in pb], 'tmq_bets', [tuple(x) for x in tq])
