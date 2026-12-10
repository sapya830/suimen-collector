import sqlite3,time
t=time.time()
c=sqlite3.connect('file:suimen.db?mode=ro',uri=True)
r=c.execute("pragma quick_check(20)").fetchall()
open('analysis/wf/quick_check.txt','w').write(repr(r)+f"\nsec {time.time()-t:.0f}\n")
