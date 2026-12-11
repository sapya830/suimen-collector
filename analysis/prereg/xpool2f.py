"""2連複 cross-pool 事前登録ルールの集計（読み取りのみ）。

事前登録文書: reports/prereg_2f_crosspool_2026-12-12.md
このファイルは承認後に凍結する（SHA256 を事前登録文書に記録）。凍結後は変更しない。

使い方（WSL）:
  ./.venv/bin/python3 -u analysis/prereg/xpool2f.py coverage 2026-12-12 [2026-12-12] [out.json]
  ./.venv/bin/python3 -u analysis/prereg/xpool2f.py eval     2026-12-12 2027-03-11 [out.json]

定義（事前登録どおり）
- 締切時刻 C: race.close_at（番組表の締切予定、JST）。odds_ts.fetched_at は UTC。
- 2連複板 S2: 2f のスナップショットで fetched_at <= C-120秒 のうち最新のもの（15点すべて正のオッズ）。
- 3連単板 S3: 3t のスナップショットで fetched_at <= C-60秒 のうち |t3-t2| が最小のもの（120点すべて正のオッズ）。
  |t3-t2| <= 60秒 を満たさなければ、そのレースは判断なし（対象外）。
- 判断時刻 T = max(t2, t3)。T より後の情報は使わない。
- 3連単逆算確率: q_c = (1/o_c) / Σ(1/o)。2連複 {a,b} の確率 = 1・2着が {a,b} の 3連単8点の q の和。
- EV = 2連複確率 × S2 の 2連複オッズ。
- 主ルール（採用判定の対象はこれ1本）: 10 <= S2オッズ < 20 かつ EV >= 1.3。該当目を各100円。
- 払戻: payout の 2f（確定配当）。2f 払戻が無いレース（不成立・中止）は対象外。
- CI: 買い目のあるレース単位で復元抽出 10,000回、seed 20261212、2.5%点と97.5%点。
"""
import sqlite3, sys, json, datetime as dt
from collections import defaultdict
import numpy as np

DB = 'file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro'
JST = dt.timezone(dt.timedelta(hours=9))
LEAD2 = 120      # 2連複板は締切120秒前以前
LEAD3 = 60       # 3連単板は締切60秒前以前
MAXDT = 60       # 券種間の時刻差の上限（秒）
BAND = (10.0, 20.0)
TH = 1.3
SEC = [((1.0, 30.0), 1.0)]   # 副次（記述のみ・採用判定に使わない）: 30倍未満・EV>=1.0
SEED = 20261212
NBOOT = 10000


def conn():
    c = sqlite3.connect(DB, uri=True, timeout=60)
    c.execute('pragma busy_timeout=60000')
    return c


def dates(d1, d2):
    a = dt.date.fromisoformat(d1); b = dt.date.fromisoformat(d2)
    while a <= b:
        yield a.isoformat(); a += dt.timedelta(days=1)


def snaps(c, rid, bt):
    out = defaultdict(dict)
    for combo, o, t in c.execute(
            "select combo,odds,fetched_at from odds_ts where race_id=? and bet_type=?", (rid, bt)):
        out[t][combo] = o
    return {dt.datetime.fromisoformat(t): v for t, v in out.items()}


def full(v, n):
    return len(v) == n and all(o is not None and o > 0 for o in v.values())


def key2(s):
    a, b = s.split('-')[:2]
    return '-'.join(sorted((a, b)))


def race_record(c, rid, d, close_at, now):
    close = dt.datetime.fromisoformat(f'{d}T{close_at}:00').replace(tzinfo=JST)
    r = {'rid': rid, 'close': close_at}
    if close > now:
        r['status'] = 'future'; return r
    s2 = snaps(c, rid, '2f')
    pre2 = sorted(t for t in s2 if (close - t).total_seconds() >= LEAD2)
    r['n2f_pre'] = len(pre2)
    if not pre2:
        r['status'] = 'no_2f'; return r
    t2 = pre2[-1]
    r['lead2'] = (close - t2).total_seconds()
    if not full(s2[t2], 15):
        r['status'] = 'bad_2f'; return r
    s3 = snaps(c, rid, '3t')
    c3 = [t for t in s3 if (close - t).total_seconds() >= LEAD3]
    if not c3:
        r['status'] = 'no_3t'; return r
    t3 = min(c3, key=lambda t: abs((t - t2).total_seconds()))
    r['dt'] = (t3 - t2).total_seconds()
    if abs(r['dt']) > MAXDT:
        r['status'] = 'dt_over'; return r
    if not full(s3[t3], 120):
        r['status'] = 'bad_3t'; return r
    r['lead_T'] = (close - max(t2, t3)).total_seconds()
    inv = {k: 1.0 / o for k, o in s3[t3].items()}
    z = sum(inv.values())
    p2 = defaultdict(float)
    for k, v in inv.items():
        p2[key2(k)] += v / z
    o2 = {key2(k): o for k, o in s2[t2].items()}
    fin = [t for t in s2 if t > close]
    o2f = {key2(k): o for k, o in s2[max(fin)].items()} if fin else {}
    pay = c.execute("select combo,amount from payout where race_id=? and bet_type='2f'", (rid,)).fetchone()
    if not pay or pay[0] is None or pay[1] is None:
        r['status'] = 'no_payout'; return r
    r['status'] = 'ok'
    r['win'] = key2(pay[0]); r['amount'] = pay[1]
    r['p'] = dict(p2); r['o'] = o2; r['o_final'] = o2f
    return r


def collect(d1, d2):
    c = conn()
    now = dt.datetime.now(JST)
    recs = []
    for d in dates(d1, d2):
        for rid, jcd, no, ca in c.execute(
                "select id,jcd,race_no,close_at from race where race_date=? and close_at is not null order by close_at", (d,)).fetchall():
            r = race_record(c, rid, d, ca, now)
            r.update(date=d, jcd=jcd, race_no=no, hour=int(ca[:2]))
            recs.append(r)
    return recs


def q(a, ps):
    return [round(float(np.percentile(a, p)), 1) for p in ps] if len(a) else None


def coverage(recs):
    done = [r for r in recs if r['status'] != 'future']
    n = len(done)
    st = defaultdict(int)
    for r in done: st[r['status']] += 1
    has2 = [r for r in done if r.get('n2f_pre')]
    out = {'races_closed': n, 'status': dict(st),
           'rate_2f_pre': round(len(has2) / n, 4) if n else None,
           'rate_ok': round(st['ok'] / n, 4) if n else None,
           'lead2_sec_q10_50_90': q([r['lead2'] for r in has2], (10, 50, 90)),
           'abs_dt_sec_q10_50_90': q([abs(r['dt']) for r in done if 'dt' in r], (10, 50, 90)),
           'lead_T_sec_q10_50_90': q([r['lead_T'] for r in done if 'lead_T' in r], (10, 50, 90))}
    for name, f in (('by_jcd', lambda r: r['jcd']), ('by_hour', lambda r: r['hour']),
                    ('by_race_no', lambda r: r['race_no']), ('by_date', lambda r: r['date']),
                    ('night_vs_day', lambda r: 'night(>=17:00)' if r['hour'] >= 17 else 'day')):
        g = defaultdict(lambda: [0, 0, 0])
        for r in done:
            k = f(r); g[k][0] += 1; g[k][1] += bool(r.get('n2f_pre')); g[k][2] += r['status'] == 'ok'
        out[name] = {str(k): {'n': v[0], 'pre2f': round(v[1] / v[0], 3), 'ok': round(v[2] / v[0], 3)}
                     for k, v in sorted(g.items())}
    return out


def bets(recs, band, th, odds_key='o'):
    rows = []
    for r in recs:
        if r['status'] != 'ok': continue
        od = r[odds_key]
        if not od: continue
        for k, o in od.items():
            if band[0] <= o < band[1] and r['p'].get(k, 0) * o >= th:
                rows.append((r['rid'], r['date'], k, o, r['p'][k], r['amount'] if k == r['win'] else 0))
    return rows


def summarize(rows, nrace):
    if not rows: return {'bets': 0, 'races_ok': nrace}
    pay = np.array([x[5] for x in rows], float)
    byr = defaultdict(lambda: [0, 0.0])
    for x in rows: byr[x[0]][0] += 1; byr[x[0]][1] += x[5]
    n_r = np.array([v[0] for v in byr.values()]); p_r = np.array([v[1] for v in byr.values()])
    rng = np.random.default_rng(SEED)
    bs = []
    for _ in range(NBOOT):
        ix = rng.integers(0, len(n_r), len(n_r))
        bs.append(p_r[ix].sum() / (100 * n_r[ix].sum()))
    cum = np.cumsum(pay - 100); dd = float((np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]).max())
    return {'bets': len(rows), 'races_with_bet': len(byr), 'races_ok': nrace,
            'roi': round(pay.sum() / (100 * len(rows)), 4),
            'ci95': [round(float(np.percentile(bs, 2.5)), 4), round(float(np.percentile(bs, 97.5)), 4)],
            'hit_rate': round(float((pay > 0).mean()), 4),
            'mean_inv_odds': round(float(np.mean([1 / x[3] for x in rows])), 4),
            'mean_p3t': round(float(np.mean([x[4] for x in rows])), 4),
            'max_dd_yen': dd}


def evaluate(recs):
    nok = sum(r['status'] == 'ok' for r in recs)
    out = {'primary': {'rule': f'{BAND[0]}<=o2f<{BAND[1]} & EV>={TH}', **summarize(bets(recs, BAND, TH), nok)},
           'secondary_descriptive': {}}
    out['secondary_descriptive']['primary_rule_with_final_2f_odds(hindsight)'] = summarize(bets(recs, BAND, TH, 'o_final'), nok)
    for band, th in SEC:
        out['secondary_descriptive'][f'{band[0]}<=o2f<{band[1]} & EV>={th}'] = summarize(bets(recs, band, th), nok)
    return out


if __name__ == '__main__':
    mode, d1 = sys.argv[1], sys.argv[2]
    d2 = sys.argv[3] if len(sys.argv) > 3 and not sys.argv[3].endswith('.json') else d1
    outp = sys.argv[-1] if sys.argv[-1].endswith('.json') else None
    recs = collect(d1, d2)
    res = {'mode': mode, 'from': d1, 'to': d2, 'coverage': coverage(recs)}
    if mode == 'eval':
        res['eval'] = evaluate(recs)
    s = json.dumps(res, ensure_ascii=False, indent=1)
    if outp:
        open(outp, 'w').write(s)
    print(s if mode == 'eval' else json.dumps({k: v for k, v in res['coverage'].items() if not k.startswith('by_')}, ensure_ascii=False))
