"""単勝WF検証の前処理（読み取りのみ）。resid_data/y*.npz と wf/boards.npz、suimen.db の単勝 odds_ts から小さな配列を作る。
2026-12-12 レビュー対応: WSL のパスに対応。suimen の実測単勝ドリフト（締切60秒前以前の最後の板→確定）を w_* として追加。
  python3 win_wf_prep.py ~/winwf/base.npz"""
import numpy as np, os, sys, sqlite3
from datetime import datetime, timedelta
ROOT = os.environ.get('SUIMEN_ROOT', '/mnt/c/Users/saqya/suimen-collector')
A = ROOT + '/analysis/'
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser('~/winwf/base.npz')
os.makedirs(os.path.dirname(OUT), exist_ok=True)
COMBO3 = [(a, b, c) for a in range(6) for b in range(6) for c in range(6) if len({a, b, c}) == 3]
F = np.zeros((120, 6), 'float32')
for j, (a, b, c) in enumerate(COMBO3): F[j, a] = 1
def p1of(O):
    q = np.where(np.isfinite(O) & (O > 0), 1 / O, 0); s = q.sum(1, keepdims=True); s[s == 0] = np.nan
    return (q / s) @ F
K = []; OW = []; PW = []; P1 = []
for yy in range(2017, 2026):
    z = np.load(A + f'archive/resid_data/y{yy}.npz'); ok = z['ok']
    K.append(z['race_key'][ok]); OW.append(z['OW'][ok]); PW.append(z['PW'][ok]); P1.append(p1of(z['O3'][ok]).astype('float32'))
    print(yy, ok.sum(), flush=True)
b = np.load(A + 'wf/boards.npz')
okb = (b['win'] >= 0) & np.isfinite(b['O60']).any(1) & np.isfinite(b['OF']).any(1)
p60 = p1of(b['O60'][okb]); pF = p1of(b['OF'][okb]); wl = np.array([COMBO3[w][0] for w in b['win'][okb]])
# --- 実測の単勝ドリフト（suimen.db 読み取りのみ） ---
c = sqlite3.connect(f'file:{ROOT}/suimen.db?mode=ro', uri=True, timeout=60); c.execute('pragma busy_timeout=60000')
races = c.execute("select id,race_date,close_at from race where race_date>='2026-12-09' and close_at is not null").fetchall()
W60 = []; WF = []; WL = []; WS = []; WR = []
for rid, d, ca in races:
    ts = [r[0] for r in c.execute("select distinct fetched_at from odds_ts where race_id=? and bet_type='win' order by fetched_at", (rid,))]
    if len(ts) < 2: continue
    close = datetime.strptime(f"{d} {ca}", "%Y-%m-%d %H:%M") - timedelta(hours=9)
    lim = (close - timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%S")
    fin = (close + timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%S")
    pre = [t for t in ts if t[:19] <= lim]; post = [t for t in ts if t[:19] > fin]
    if not pre or not post: continue
    def bd(t):
        o = np.full(6, np.nan)
        for k, v in c.execute("select combo,odds from odds_ts where race_id=? and bet_type='win' and fetched_at=?", (rid, t)):
            if v and str(k)[:1].isdigit() and 1 <= int(str(k)[0]) <= 6: o[int(str(k)[0]) - 1] = v
        return o
    w = c.execute("select lane from result where race_id=? and trim(rank) in ('1','01')", (rid,)).fetchone()
    if not w: continue
    W60.append(bd(pre[-1])); WF.append(bd(post[-1])); WL.append(int(w[0]) - 1); WR.append(rid)
    WS.append((close - datetime.strptime(pre[-1][:19], "%Y-%m-%dT%H:%M:%S")).total_seconds())
print('win drift races', len(WL), flush=True)
np.savez_compressed(OUT, K=np.concatenate(K), OW=np.concatenate(OW), PW=np.concatenate(PW), P1=np.concatenate(P1),
    b_p60=p60.astype('float32'), b_pF=pF.astype('float32'), b_wl=wl, b_d=b['dates'][okb],
    w_O60=np.array(W60).reshape(-1, 6), w_OF=np.array(WF).reshape(-1, 6), w_wl=np.array(WL, int), w_secs=np.array(WS), w_rid=np.array(WR))
print('DONE', OUT)
