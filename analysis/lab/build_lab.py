"""分析ページ（/lab）用の派生DBを作る。
入力（読み取り専用）: suimen.db（2024-01〜の番組・結果・払戻・気象）、data/manshu.db（グレード・開催区分・種別）
出力: data/lab.db（毎回作り直し。月ごとに読み込んでメモリを抑える）
  races   : 1レース1行。絞り込み条件・勝ち艇・決まり手・払戻
  entries : 1艇1行。コース・着順・ST・選手情報（絞り込み条件も持つので結合なしで集計できる）
使い方: python3 -u analysis/lab/build_lab.py [--out data/lab.db]
"""
import os
import sqlite3
import sys
import time
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
P = lambda *x: os.path.join(ROOT, *x)  # noqa: E731
OUT = sys.argv[sys.argv.index('--out') + 1] if '--out' in sys.argv else P('data', 'lab.db')


def ro(p):
    c = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=60)
    c.execute("pragma busy_timeout=60000")
    return c


def fnum(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


t0 = time.time()
# グレード・開催区分・種別は万舟率DBから借りる（無ければ空）
meta_r = {}
if os.path.exists(P('data', 'manshu.db')):
    m = ro(P('data', 'manshu.db'))
    for d, j, r, g, rc, ses in m.execute("select date, jcd, race_no, grade, race_class, session from races where date>='2024-01-01'"):
        meta_r[(d, j, r)] = (g, rc, ses)
    m.close()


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
o = sqlite3.connect(OUT + '.tmp')
o.executescript("""
create table races(race_id int primary key, d text, ym text, jcd int, rno int, grade text, rclass text, session text,
  wind int, wave int, wdir text, win_lane int, win_course int, kim text, combo3t text, p3t int, p2t int, p3f int,
  nshift int, c1_exrank int, c1_grade text, c1_st real);
create table entries(race_id int, d text, jcd int, rno int, grade text, rclass text, session text, wind int, wave int, nshift int,
  lane int, course int, rank int, st real, kim text, reg_no int, name text, rgrade text, nat_win real, motor2 real, ex_rank int,
  primary key(race_id, lane));
""")
s = ro(P('suimen.db'))
venues = dict(s.execute("select jcd, name from venue"))
months = [r[0] for r in s.execute("select distinct substr(race_date,1,7) from race order by 1")]
nr = ne = 0
for ym in months:
    lo, hi = ym + '-01', ym + '-31'
    races = {}
    for rid, d, j, rno, gc, wind, wave, wdir in s.execute("""
        select r.id, r.race_date, r.jcd, r.race_no, r.grade_class, rc.wind_speed_m, rc.wave_cm, rc.wind_dir
        from race r left join race_condition rc on rc.race_id=r.id
        where r.race_date between ? and ?""", (lo, hi)):
        g, rc_, ses = meta_r.get((d, j, rno), (None, None, None))
        races[rid] = dict(d=d, j=j, rno=rno, g=g, rc=rc_ or rcls(gc), ses=ses, wind=wind, wave=wave, wdir=wdir)
    pay = defaultdict(dict)
    for rid, bt, combo, amt in s.execute("""
        select p.race_id, p.bet_type, p.combo, p.amount from payout p join race r on r.id=p.race_id
        where r.race_date between ? and ? and p.bet_type in ('3t','2t','3f') and p.amount>0""", (lo, hi)):
        cur = pay[rid].get(bt)
        if cur is None or amt > cur[1]:
            pay[rid][bt] = (combo, amt)
    ent = defaultdict(list)
    for rid, lane, rank, course, st, kim, reg, name, ex, gr, nw, m2 in s.execute("""
        select x.race_id, x.lane, x.rank, x.entry_course, x.start_timing, x.kimarite, x.reg_no, x.name, x.exhibition,
               pe.grade, pe.nat_win, pe.motor_top2
        from result x join race r on r.id=x.race_id
        left join program_entry pe on pe.race_id=x.race_id and pe.lane=x.lane
        where r.race_date between ? and ?""", (lo, hi)):
        ent[rid].append((lane, rank, course, st, kim, reg, name, ex, gr, nw, m2))
    rrows, erows = [], []
    for rid, es in ent.items():
        R = races.get(rid)
        if not R: continue
        exs = sorted(e[7] for e in es if e[7])
        exr = {e[0]: (exs.index(e[7]) + 1 if e[7] else None) for e in es}
        win = next((e for e in es if e[1] in ('01', '1')), None)
        c1 = next((e for e in es if e[2] == 1), None)
        nshift = int(any(e[2] and e[2] != e[0] for e in es))
        p3 = pay[rid].get('3t'); p2 = pay[rid].get('2t'); pf = pay[rid].get('3f')
        rrows.append((rid, R['d'], ym, R['j'], R['rno'], R['g'], R['rc'], R['ses'], R['wind'], R['wave'], R['wdir'],
                      win[0] if win else None, win[2] if win else None, win[4] if win else None,
                      p3[0] if p3 else None, p3[1] if p3 else None, p2[1] if p2 else None, pf[1] if pf else None,
                      nshift, exr.get(c1[0]) if c1 else None, c1[8] if c1 else None, fnum(c1[3]) if c1 else None))
        for (lane, rank, course, st, kim, reg, name, ex, gr, nw, m2) in es:
            rk = int(rank) if rank and rank.isdigit() and rank != '00' else 0  # 0=失格・欠場・F等
            erows.append((rid, R['d'], R['j'], R['rno'], R['g'], R['rc'], R['ses'], R['wind'], R['wave'], nshift,
                          lane, course, rk, fnum(st), kim if rk == 1 else None, reg, (name or '').replace('　', ''),
                          gr, nw, m2, exr.get(lane)))
    o.executemany("insert or replace into races values(" + ",".join("?" * 22) + ")", rrows)
    o.executemany("insert or replace into entries values(" + ",".join("?" * 21) + ")", erows)
    o.commit()
    nr += len(rrows); ne += len(erows)
    print(f"{ym} races={len(rrows)} entries={len(erows)}", flush=True)
s.close()
o.executescript("""
create index ix_r_d on races(d); create index ix_r_jd on races(jcd, d);
create index ix_e_d on entries(d); create index ix_e_jd on entries(jcd, d); create index ix_e_reg on entries(reg_no, d);
create table venue(jcd int primary key, name text);
create table racers as select reg_no, max(name) name, max(d) last, count(*) n from entries where reg_no is not null group by reg_no;
create index ix_racers_name on racers(name);
create table meta(k text, v text);
""")
o.executemany("insert into venue values(?,?)", sorted(venues.items(), key=lambda x: int(x[0])))
last = o.execute("select max(d) from races").fetchone()[0]
first = o.execute("select min(d) from races").fetchone()[0]
o.executemany("insert into meta values(?,?)", [('built', time.strftime('%Y-%m-%d %H:%M:%S')), ('first_date', first), ('last_date', last)])
o.commit(); o.close()
os.replace(OUT + '.tmp', OUT)
print(f"ok races={nr} entries={ne} {first}..{last} {time.time()-t0:.0f}s out={OUT}", flush=True)
