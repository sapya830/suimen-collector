"""万舟率（3連単払戻10,000円以上の割合）の派生DBを作る。
入力（すべて読み取り専用）:
  2011-08〜2019-12 archive/features_base.db（PC-KYOTEI由来）
  2020-01〜       analysis/opendata/opendata.db（Open API、日次補完で更新）
  それ以降の日     suimen.db（本番。グレード不明）
出力: data/manshu.db（毎回作り直し）
  races   : 1レース1行（date,jcd,race_no,grade,race_class,close_hm,session,payout3t,manshu,src）
  summary : 軸(dim)×値(key)×期間(period)の件数・万舟数・万舟率・平均払戻
使い方: python3 analysis/manshu/build_manshu.py [--out data/manshu.db]
"""
import sqlite3, sys, os, time
from collections import defaultdict
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
P = lambda *x: os.path.join(ROOT, *x)
OUT = sys.argv[sys.argv.index('--out')+1] if '--out' in sys.argv else P('data', 'manshu.db')
TH = 10000
G_ARC = {1:'SG', 2:'PG1', 3:'G1', 4:'G2', 5:'G3', 9:'一般'}
G_OD  = {1:'SG', 2:'G1', 3:'G2', 4:'G3', 5:'一般', 6:'PG1'}

def ro(p, imm=False):
    return sqlite3.connect(f"file:{p}?mode=ro{'&immutable=1' if imm else ''}", uri=True, timeout=30)

rows = []  # (date, jcd, rno, grade, race_class, close_hm, payout, src)
# 1) archive
a = ro(P('archive', 'features_base.db'), True)
for d, j, r, gc, mei, sh, amt in a.execute("""
  select r.d, r.jcd, r.race_no, r.grade_code, r.race_mei, r.shimekiri, max(p.amount)
  from races r join payout p on p.race_key=r.race_key and p.bet_type='3t'
  where r.d < 20200101 and p.amount > 0 group by r.race_key"""):
    d = str(d); sh = (sh or '').strip()
    rows.append((f"{d[:4]}-{d[4:6]}-{d[6:]}", j, r, G_ARC.get(gc), mei, f"{sh[:2]}:{sh[2:4]}" if len(sh) == 4 else None, amt, 'archive'))
a.close()
# 2) opendata
o = ro(P('analysis', 'opendata', 'opendata.db'))
od_max = None
for d, j, r, gn, gcls, ca, amt in o.execute("""
  select r.race_date, r.jcd, r.race_no, r.grade_number, r.grade_class, r.close_at, max(p.amount)
  from race r join payout p on p.race_id=r.id and p.bet_type='3t'
  where p.amount > 0 group by r.id"""):
    rows.append((d, j, r, G_OD.get(gn), gcls, (ca or '')[-8:-3] if ca and len(ca) > 5 else ca, amt, 'opendata'))
    od_max = d if od_max is None or d > od_max else od_max
o.close()
# 3) suimen.db（opendataに無い日だけ）
s = ro(P('suimen.db'))
for d, j, r, gcls, ca, amt in s.execute("""
  select r.race_date, r.jcd, r.race_no, r.grade_class, r.close_at, max(p.amount)
  from race r join payout p on p.race_id=r.id and p.bet_type='3t'
  where p.amount > 0 and r.race_date > ? group by r.id""", (od_max or '0000',)):
    rows.append((d, j, r, None, gcls, ca, amt, 'suimen'))
venues = dict(s.execute("select jcd, name from venue"))
s.close()

# 開催区分：場×日の締切時刻から判定
# 中止で後半が欠けても判定がぶれないよう、払戻の有無に関係なく番組の締切時刻を使う
day = defaultdict(list)
a = ro(P('archive', 'features_base.db'), True)
for d, j, sh in a.execute("select d, jcd, shimekiri from races where d < 20200101"):
    d = str(d); sh = (sh or '').strip()
    if len(sh) == 4: day[(f"{d[:4]}-{d[4:6]}-{d[6:]}", j)].append(f"{sh[:2]}:{sh[2:4]}")
a.close()
o = ro(P('analysis', 'opendata', 'opendata.db'))
for d, j, ca in o.execute("select race_date, jcd, close_at from race where close_at is not null"):
    day[(d, j)].append(ca[-8:-3] if len(ca) > 5 else ca)
o.close()
s = ro(P('suimen.db'))
for d, j, ca in s.execute("select race_date, jcd, close_at from race where close_at is not null and race_date > ?", (od_max or '0000',)):
    day[(d, j)].append(ca)
s.close()
def sess(ts):
    if not ts: return None
    first, last = min(ts), max(ts)
    if last >= '22:00': return 'ミッドナイト'
    if last >= '19:30': return 'ナイター'
    if first < '09:30' and last < '17:00': return 'モーニング'
    return 'デイ'
SES = {k: sess(v) for k, v in day.items()}

def rcls(m):
    m = m or ''
    if '優勝' in m and '準' not in m: return '優勝戦'
    if '準優' in m: return '準優勝戦'
    if '予選' in m: return '予選'
    if 'ドリーム' in m: return 'ドリーム戦'
    if '一般' in m: return '一般戦'
    return '特選・選抜等'

for x in (OUT + '.tmp', OUT + '.tmp-journal'):
    if os.path.exists(x): os.remove(x)
c = sqlite3.connect(OUT + '.tmp')
c.execute("""create table races(date text, jcd int, venue text, race_no int, grade text, race_class text, race_mei text,
  close_hm text, session text, payout3t int, manshu int, src text, primary key(date,jcd,race_no))""")
c.executemany("insert or replace into races values(?,?,?,?,?,?,?,?,?,?,?,?)",
  [(d, j, venues.get(j), r, g, rcls(m), m, ch, SES.get((d, j)), amt, int(amt >= TH), src) for d, j, r, g, m, ch, amt, src in rows])
c.execute("create table summary(dim text, key text, period text, n int, manshu int, rate real, avg_payout real)")
dims = {'all': "'全体'", 'venue': "printf('%02d ',jcd)||coalesce(venue,'')", 'year': "substr(date,1,4)", 'month': "substr(date,6,2)",
        'ym': "substr(date,1,7)", 'grade': "coalesce(grade,'不明')", 'session': "coalesce(session,'不明')",
        'race_no': "printf('%02dR',race_no)", 'race_class': "race_class",
        'venue_session': "printf('%02d ',jcd)||coalesce(venue,'')||'/'||coalesce(session,'不明')"}
last = c.execute("select max(date) from races").fetchone()[0]
periods = {'all': "1", 'since2020': "date>='2020-01-01'",
           'last365': f"date>date('{last}','-365 day')", 'last90': f"date>date('{last}','-90 day')", 'last30': f"date>date('{last}','-30 day')"}
for dn, expr in dims.items():
    for pn, w in periods.items():
        if dn == 'ym' and pn != 'all': continue
        c.execute(f"""insert into summary select '{dn}', {expr}, '{pn}', count(*), sum(manshu), round(avg(manshu)*100,2), round(avg(payout3t))
                      from races where {w} group by 2""")
c.execute("create table meta(k text, v text)")
c.executemany("insert into meta values(?,?)", [('built', time.strftime('%Y-%m-%d %H:%M:%S')), ('threshold', str(TH)), ('last_date', last),
  ('opendata_max', od_max or ''), ('definition', '3連単払戻(100円あたり、同着は最大)>=10000円。不成立・中止・返還のみは除外')])
c.commit(); c.close()
os.replace(OUT + '.tmp', OUT)
print(f"ok rows={len(rows)} last={last} out={OUT}")
