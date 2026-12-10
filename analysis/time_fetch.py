import time, sys
sys.path.insert(0,'.')
from collector.realtime import fetch_odds_grouped
for i in range(2):
    t=time.time(); g=fetch_odds_grouped(("3t",),7,10,"20261209"); print("3t fetch sec",round(time.time()-t,1),{k:len(v) for k,v in g.items()},flush=True)
