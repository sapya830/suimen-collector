"""[指摘6] paper 記録を件数ではなくレース単位ブートストラップCIで報告する（読み取りのみ）。
  python3 paper_ci.py  → 各記録の 精算済み件数・回収率・95%CI・CI下限"""
import os, sqlite3, json
import numpy as np, pandas as pd
ROOT = os.environ.get('SUIMEN_ROOT', '/mnt/c/Users/saqya/suimen-collector')
c = sqlite3.connect(f'file:{ROOT}/suimen.db?mode=ro', uri=True, timeout=60); c.execute('pragma busy_timeout=60000')
def race_boot(df, B=2000, seed=0):
    g = df.groupby('race_id')[['stake', 'payout']].sum(); n = len(g)
    if n < 2: return [None, None]
    rng = np.random.default_rng(seed); j = rng.integers(0, n, (B, n))
    v = g.payout.to_numpy()[j].sum(1) / g.stake.to_numpy()[j].sum(1)
    return [round(float(np.percentile(v, 2.5)), 3), round(float(np.percentile(v, 97.5)), 3)]
out = {}
for t in ('paper_bets', 'paper_f_bets', 'paper_win_bets'):
    cols = [r[1] for r in c.execute(f'pragma table_info({t})')]
    extra = ', rule' if 'rule' in cols else ''
    df = pd.read_sql_query(f'select race_id, stake, payout{extra} from {t} where settled_at is not null', c)
    groups = [('all', df)] + ([(r, d) for r, d in df.groupby('rule')] if extra else [])
    for name, d in groups:
        out[f'{t}:{name}'] = dict(bets=len(d), races=int(d.race_id.nunique()), roi=round(float(d.payout.sum() / d.stake.sum()), 4) if len(d) else None,
                                  ci95=race_boot(d))
print(json.dumps(out, ensure_ascii=False, indent=1))
json.dump(out, open(f'{ROOT}/analysis/wf/paper_ci.json', 'w'), ensure_ascii=False, indent=1)
