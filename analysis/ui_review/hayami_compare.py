import sys, time, collections
from datetime import date
from dataclasses import asdict
S = sys.argv[1]
sys.path.insert(0, '.'); sys.path.insert(0, S + '/pk')
from collector.download import fetch_text
import pmid.parse_b as PO, ph.parse_b as PN  # pmid=修正前(master)、ph=修正後の parse_b.py を S/pk に置いて使う
days = [date(2024,1,10), date(2025,7,20), date(2026,1,15), date(2026,4,10), date(2026,7,2), date(2026,8,15), date(2026,10,25), date(2026,11,20), date(2026,12,6), date(2026,12,13), date(2026,12,14)]
T = collections.Counter(); newdist = collections.Counter(); olddist = collections.Counter(); ex = []
for d in days:
    raw = fetch_text('B', d); time.sleep(1)
    for vo, vn in zip(PO.parse_b_bytes(raw), PN.parse_b_bytes(raw)):
        for ro, rn in zip(vo.races, vn.races):
            for eo, en in zip(ro.entries, rn.entries):
                a, b = asdict(eo), asdict(en); T['rows'] += 1
                ks = [k for k in a if a[k] != b[k]]
                if ks and ks != ['hayami']: T['OTHER'] += 1
                if 'hayami' in ks:
                    T['hayami_changed'] += 1
                    T['old>20' if (eo.hayami or 0) > 20 else ('old_none' if eo.hayami is None else 'old<=20')] += 1
                    if len(ex) < 6 and (eo.hayami or 0) <= 20: ex.append((d.isoformat(), eo.hayami, en.hayami))
                newdist['none' if en.hayami is None else ('>20' if en.hayami > 20 else 'ok')] += 1
                olddist['none' if eo.hayami is None else ('>20' if eo.hayami > 20 else 'ok')] += 1
print(dict(T)); print('old', dict(olddist)); print('new', dict(newdist)); print(ex)
