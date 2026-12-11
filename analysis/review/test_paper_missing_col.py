"""paper_rule / paper_rule_f の欠落列 skip のテスト（本番DBは読み取りのみ）。
空の一時DBを main にし、suimen.db を読み取り専用で ATTACH する。paper_* テーブルは一時DB側に作られるので、本番の記録には書き込まない。
  T1 通常: 本番で記録済みのレースを再判断 → 本番の買い目と一致すること
  T2 欠落: build_features の出力から列を1つ落とす → status=skip、理由つき、買い目0
  T3 突合: settle()/summary() が skip 混在でも動き、T1 の的中・払戻が本番と一致すること"""
import sqlite3, sys, os, tempfile, json
from pathlib import Path
WT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(WT))
ROOT = os.environ.get('SUIMEN_ROOT', '/mnt/c/Users/saqya/suimen-collector')
from ml import paper_rule as pr, paper_rule_f as pf
pr.MODEL_DIR = Path(ROOT) / 'ml/models/paper'; pf.MODEL_DIR = Path(ROOT) / 'ml/models/paper_f'
tmp = tempfile.mktemp(suffix='.db')
c = sqlite3.connect(f'file:{tmp}', uri=True, timeout=60)
c.execute(f"ATTACH DATABASE 'file:{ROOT}/suimen.db?mode=ro' AS src"); c.execute('pragma busy_timeout=60000')
pr.ensure_tables(c); pf.ensure_tables(c)
assert c.execute("select count(*) from main.paper_decisions").fetchone()[0] == 0
res = {}
# 本番で精算済み・買い目ありのレース（的中を含むもの優先）
A = [r[0] for r in c.execute("select race_id from src.paper_bets where settled_at is not null group by race_id order by max(hit) desc, race_id desc limit 3")]
AF = [r[0] for r in c.execute("select race_id from src.paper_f_bets where settled_at is not null group by race_id order by max(hit) desc, race_id desc limit 3")]
Bk = [r[0] for r in c.execute("select race_id from src.paper_decisions where race_id not in (select race_id from src.paper_bets) order by race_id desc limit 2")]
def prod_bets(t, rid): return sorted((x[0], round(x[1], 6)) for x in c.execute(f"select combo, ev from src.{t} where race_id=?", (rid,)))
def test_bets(t, rid): return sorted((x[0], round(x[1], 6)) for x in c.execute(f"select combo, ev from main.{t} where race_id=?", (rid,)))
# T1
for mod, tb, ids in ((pr, 'paper_bets', A), (pf, 'paper_f_bets', AF)):
    for rid in ids:
        r = mod.record(c, rid)
        res[f'T1 {mod.__name__} {rid}'] = dict(status=r['status'], n_bets=len(r['bets']), same_as_prod=test_bets(tb, rid) == prod_bets(tb, rid))
# T2
orig_pr, orig_pf = pr.build_features, pf.build_features
def drop(col):
    def f(*a, **k):
        df = orig_pr(*a, **k); return df.drop(columns=[col])
    return f
pr.build_features = drop('racer_win_rate'); pf.build_features = drop('racer_win_rate')
for mod, tdec, tb in ((pr, 'paper_decisions', 'paper_bets'), (pf, 'paper_f_decisions', 'paper_f_bets')):
    for rid in Bk:
        r = mod.record(c, rid)
        row = c.execute(f"select status, n_bets, note from main.{tdec} where race_id=?", (rid,)).fetchone()
        nb = c.execute(f"select count(*) from main.{tb} where race_id=?", (rid,)).fetchone()[0]
        res[f'T2 {mod.__name__} {rid}'] = dict(returned=r['status'], db_row=row, bets_in_db=nb)
pr.build_features, pf.build_features = orig_pr, orig_pf
res['T2 re-record after restore (existing behavior)'] = pr.record(c, Bk[0])['status']
# T3
n1, n2 = pr.settle(c), pf.settle(c)
res['T3 settled rows'] = dict(paper=n1, paper_f=n2)
for t, ids in (('paper_bets', A), ('paper_f_bets', AF)):
    for rid in ids:
        q = f"select combo, hit, payout from {{}}.{t} where race_id=? order by combo"
        res[f'T3 {t} {rid} hit/payout same as prod'] = c.execute(q.format('main'), (rid,)).fetchall() == c.execute(q.format('src'), (rid,)).fetchall()
res['T3 summary paper'] = pr.summary(c); res['T3 summary paper_f'] = pf.summary(c)
res['prod tables untouched (main has own copies)'] = c.execute("select count(*) from src.paper_decisions").fetchone()[0] > 0
print(json.dumps(res, ensure_ascii=False, indent=1, default=str))
c.close(); os.remove(tmp)
