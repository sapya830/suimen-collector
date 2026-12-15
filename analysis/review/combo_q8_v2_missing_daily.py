"""COMBO-Q8 v2 草案の共通除外（板の条件）を日別に数える。読み取りのみ。結果・払戻は読まない。
板の条件: t2=締切270〜150秒前の最後の2連複、t3=180〜60秒前の最後の3連単、t3'=420〜240秒前の最後の3連単、
|t3−t2|≤150、2連複15通りが数値（NULL無し）、2連複の0.0が5組未満、3連単120通りが正の数値、出走6艇。
（自前モデルの欠け＝degraded は数えていない）
使い方: ./.venv/bin/python3 analysis/review/combo_q8_v2_missing_daily.py 2026-12-16 [2026-12-17 ...]
"""
import sys, sqlite3
from datetime import datetime, timedelta, timezone
from collections import Counter
c = sqlite3.connect("file:suimen.db?mode=ro", uri=True, timeout=60); c.execute("PRAGMA busy_timeout=10000")
def ts(s):
    t = datetime.fromisoformat(s); return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
now = datetime.now(timezone.utc)
for d in sys.argv[1:]:
    N = 0; bad = 0; R = Counter()
    for rid, ca in c.execute("select id,close_at from race where race_date=? and close_at is not null", (d,)).fetchall():
        cu = (datetime.strptime(f"{d} {ca}", "%Y-%m-%d %H:%M") - timedelta(hours=9)).replace(tzinfo=timezone.utc)
        if cu > now - timedelta(minutes=5): continue
        N += 1
        B = {}
        for bt, f in c.execute("select distinct bet_type,fetched_at from odds_ts where race_id=? and bet_type in ('3t','2f')", (rid,)):
            B.setdefault(bt, []).append(((cu - ts(f)).total_seconds(), f))
        def last(bt, lo, hi):
            x = [b for b in B.get(bt, []) if lo <= b[0] <= hi]
            return min(x) if x else None
        t2, t3, t3b = last("2f", 150, 270), last("3t", 60, 180), last("3t", 240, 420)
        rs = []
        if c.execute("select count(*) from program_entry where race_id=?", (rid,)).fetchone()[0] != 6: rs.append("出走6艇でない")
        if t2 is None: rs.append("2連複の板なし(270-150秒前)")
        else:
            v = [o for (o,) in c.execute("select odds from odds_ts where race_id=? and bet_type='2f' and fetched_at=?", (rid, t2[1]))]
            if len(v) != 15 or any(o is None for o in v): rs.append("2連複に数値でない組")
            elif sum(1 for o in v if o == 0) >= 5: rs.append("2連複0.0が5組以上")
        for name, b in (("t3(180-60秒前)なし", t3), ("t3'(420-240秒前)なし", t3b)):
            if b is None: rs.append(name)
            else:
                v = [o for (o,) in c.execute("select odds from odds_ts where race_id=? and bet_type='3t' and fetched_at=?", (rid, b[1]))]
                if len(v) != 120 or any(not (o and o > 0) for o in v): rs.append(name.split("(")[0] + "の120点がそろわない")
        if t2 and t3 and abs(t2[0] - t3[0]) > 150: rs.append("時刻差>150")
        if rs: bad += 1
        for r in rs: R[r] += 1
    if N: print(d, f"対象 {N}R、除外 {bad}R（{bad / N:.1%}）", dict(R.most_common()), flush=True)
