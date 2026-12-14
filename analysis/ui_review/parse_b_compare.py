import sys, time, collections
from datetime import date, timedelta
S = sys.argv[1]
sys.path.insert(0, '.'); sys.path.insert(0, S + '/pk')
from collector.download import fetch_text
import pold.parse_b as PO, pnew.parse_b as PN
from dataclasses import asdict
days = [date(2025,7,20), date(2025,10,5), date(2026,1,15), date(2026,4,10), date(2026,7,2), date(2026,8,15), date(2026,10,25), date(2026,11,20), date(2026,12,6), date(2026,12,13), date(2026,12,14)]
tot = collections.Counter()
for d in days:
    raw = fetch_text('B', d); time.sleep(1)
    old, new = PO.parse_b_bytes(raw), PN.parse_b_bytes(raw)
    n = 0; c = collections.Counter()
    for vo, vn in zip(old, new):
        assert vo.jcd == vn.jcd and len(vo.races) == len(vn.races)
        for ro, rn in zip(vo.races, vn.races):
            assert len(ro.entries) == len(rn.entries)
            for eo, en in zip(ro.entries, rn.entries):
                n += 1; a, b = asdict(eo), asdict(en)
                ks = tuple(k for k in a if a[k] != b[k])
                if ks:
                    ok = eo.boat_no is None and ks == ('motor_top2','boat_no','boat_top2') and abs(round(eo.motor_top2,2)-en.motor_top2) < 0.006 and en.boat_no and 0 <= en.boat_top2 <= 100
                    c['fixed_ok' if ok else 'OTHER:' + str((vo.jcd, ks))] += 1
                if en.boat_no is None or en.motor_no is None or en.boat_top2 is None or en.boat_top2 > 100: c['new_bad'] += 1
    print(d, 'entries', n, dict(c), flush=True); tot.update(c)
print('TOTAL', dict(tot))
