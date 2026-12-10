import sqlite3, sys, json
sys.path.insert(0,'.')
from ml import paper_rule as pr
c=sqlite3.connect('file::memory:',uri=True)
c.execute("attach database 'file:suimen.db?mode=ro' as live")
for rid in [1075454,1075455,1075456]:
    print(json.dumps(pr.record(c,rid),ensure_ascii=False)[:200])
print(pr.record(c,1075454))
print("settled",pr.settle(c)); print(pr.summary(c))
print(c.execute("select * from paper_decisions").fetchall()[:2]); print(c.execute("select * from paper_bets").fetchall())
