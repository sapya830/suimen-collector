"""学習に使っていない本番データ（suimen.db 2025-12〜）で AI万舟率の較正を確認。suimen.db は読むだけ。"""
import sqlite3, json, sys, numpy as np
sys.path.insert(0, '/mnt/c/Users/saqya/suimen-collector')
from ml import manshu_ai
c = sqlite3.connect('file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro', uri=True, timeout=30)
rows = c.execute("""SELECT r.id, r.race_date, MAX(p.amount) FROM race r JOIN payout p ON p.race_id=r.id AND p.bet_type='3t'
                    WHERE r.race_date >= '2025-12-01' AND p.amount > 0 GROUP BY r.id""").fetchall()
ids = [r[0] for r in rows]; Y = {r[0]: int(r[2] >= 10000) for r in rows}; D = {r[0]: r[1] for r in rows}
pred = {}
for i in range(0, len(ids), 500):
    pred.update(manshu_ai.predict(c, ids[i:i + 500], ttl=0))
def ll(p, y): p = np.clip(p, 1e-6, 1 - 1e-6); return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())
def auc(p, y):
    o = np.argsort(p); r = np.empty(len(p)); r[o] = np.arange(1, len(p) + 1); n1 = y.sum(); n0 = len(y) - n1
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))
res = {}
for st in ['pre', 'post']:
    k = [r for r in ids if pred.get(r) and pred[r]['stage'] == st]
    if not k: continue
    p = np.array([pred[r]['p'] for r in k]); y = np.array([Y[r] for r in k])
    cal = []
    for lo, hi in [(0, .1), (.1, .13), (.13, .16), (.16, .19), (.19, .22), (.22, .26), (.26, .3), (.3, 1.01)]:
        m = (p >= lo) & (p < hi)
        if m.sum(): cal.append([lo, hi, int(m.sum()), round(float(p[m].mean()), 4), round(float(y[m].mean()), 4)])
    q = np.quantile(p, [.2, .8]); lo = y[p <= q[0]].mean(); hi = y[p >= q[1]].mean()
    res[st] = {'races': len(k), 'from': min(D[r] for r in k), 'to': max(D[r] for r in k), 'base': float(y.mean()), 'mean_pred': float(p.mean()),
               'logloss': ll(p, y), 'll_const': ll(np.full(len(y), y.mean()), y), 'auc': auc(p, y), 'bottom20_actual': float(lo), 'top20_actual': float(hi), 'calib': cal}
    print(st, json.dumps(res[st]), flush=True)
res['no_pred'] = sum(1 for r in ids if not pred.get(r))
json.dump(res, open('/mnt/c/Users/saqya/suimen-collector/analysis/manshu_ai/forward_result.json', 'w'), indent=1)
print('DONE', res['no_pred'])
