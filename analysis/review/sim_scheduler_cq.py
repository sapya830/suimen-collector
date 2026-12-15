"""collector/scheduler.py の巡回を仮想時計で1日分動かす（ネットにもDB書き込みにも出ない）。
12/15 の実際の締切時刻（suimen.db を読み取り専用）を使い、1ページ 10〜14秒（15% は 20〜25秒）として、
修正前（スイッチ False）と修正後（True）の取得時刻を比べる。結果・払戻は使わない。
使い方: ./.venv/bin/python3 analysis/review/sim_scheduler_cq.py [YYYY-MM-DD]
"""
import sys, random, sqlite3, statistics as st, importlib
from datetime import datetime, timedelta, date
sys.path.insert(0, ".")
import collector.scheduler as S
import collector.realtime as RT
import collector.parse_result as PR

D = sys.argv[1] if len(sys.argv) > 1 else "2026-12-15"
src = sqlite3.connect("file:suimen.db?mode=ro", uri=True, timeout=60)
rows = src.execute("select id,jcd,race_no,close_at from race where race_date=? and close_at is not null", (D,)).fetchall()
dd = date.fromisoformat(D)
PAGES = {"3t": "3t", "3f": "3f", "2t": "2tf", "2f": "2tf", "k": "k", "win": "wp", "place": "wp"}

def simulate(flag):
    random.seed(1)
    S.PRE2TF_INTERLEAVE = flag; S.T3P_GUARD = flag
    clock = {"t": datetime.combine(dd, datetime.min.time()).replace(hour=7, minute=59)}
    mono = {"v": 0.0}
    log = []
    def adv(sec):
        clock["t"] += timedelta(seconds=sec); mono["v"] += sec
    def page_time():
        return random.uniform(20, 25) if random.random() < 0.15 else random.uniform(10, 14)
    class FDT(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock["t"]
    class FT:
        @staticmethod
        def monotonic(): return mono["v"]
        @staticmethod
        def sleep(s): adv(s)
    def fake_snapshot(conn, race_id, jcd, rno, hd, bet_types=()):
        groups = {PAGES[b] for b in bet_types}
        for _ in groups: adv(page_time())
        log.append((clock["t"], race_id, tuple(bet_types)))
        return {b: (120 if b == "3t" else 15 if b == "2f" else 30) for b in bet_types}
    def fake_before(conn, race_id, jcd, rno, hd):
        adv(page_time()); return 6
    class FC:
        def execute(self, *a, **k): raise RuntimeError("no db")
        def close(self): pass
    S.datetime = FDT; S.time = FT; S.snapshot_race = fake_snapshot; S.snapshot_before = fake_before
    S.connect = lambda: FC()
    S.load_targets = lambda conn, d: [S.Target(r[0], r[1], r[2], dd.strftime("%Y%m%d"),
                         datetime.combine(dd, datetime.min.time()).replace(hour=int(r[3][:2]), minute=int(r[3][3:]))) for r in rows]
    RT._polite_get = lambda url: (adv(page_time()), "")[1]
    PR.parse_result = lambda html: {"payouts": {}}
    PR.store_result = lambda conn, rid, res: None
    S.run(dd, verbose=False)
    return log

def evaluate(log):
    close = {r[0]: datetime.combine(dd, datetime.min.time()).replace(hour=int(r[3][:2]), minute=int(r[3][3:])) for r in rows}
    per = {}
    for t, rid, bts in log:
        s = (close[rid] - t).total_seconds()
        p = per.setdefault(rid, {"3t": [], "2f": []})
        if "3t" in bts: p["3t"].append(s)
        if "2f" in bts: p["2f"].append(s)
    miss = {"2f窓外/なし": 0, "t3なし": 0, "t3'なし": 0, "差>150": 0}; n_bad = 0; t60 = []
    for rid in close:
        p = per.get(rid, {"3t": [], "2f": []})
        t2 = [s for s in p["2f"] if 150 <= s <= 270]; t2 = min(t2) if t2 else None
        t3 = [s for s in p["3t"] if 60 <= s <= 180]; t3 = min(t3) if t3 else None
        t3b = any(240 <= s <= 420 for s in p["3t"])
        a = [s for s in p["3t"] if s >= 60]
        if a: t60.append(min(a))
        bad = False
        if t2 is None: miss["2f窓外/なし"] += 1; bad = True
        if t3 is None: miss["t3なし"] += 1; bad = True
        if not t3b: miss["t3'なし"] += 1; bad = True
        if t2 and t3 and abs(t2 - t3) > 150: miss["差>150"] += 1; bad = True
        n_bad += bad
    q = lambda v, x: sorted(v)[int((len(v) - 1) * x)]
    hours = {}
    for t, rid, bts in log: hours[t.hour] = hours.get(t.hour, 0) + 1
    return {"races": len(close), "欠測(板の条件)": n_bad, "率": round(n_bad / len(close), 3), "内訳": miss,
            "3t60秒前板 中央値": round(st.median(t60), 1), "p90": round(q(t60, 0.9), 1),
            "取得呼び出し回数": len(log), "11-13時/時": [hours.get(h, 0) for h in (11, 12, 13)]}

for flag in (False, True):
    importlib.reload(S)
    print("修正後" if flag else "修正前", evaluate(simulate(flag)), flush=True)

if "--diag" in sys.argv:
    importlib.reload(S)
    log = simulate(True)
    close = {r[0]: datetime.combine(dd, datetime.min.time()).replace(hour=int(r[3][:2]), minute=int(r[3][3:])) for r in rows}
    for rid, cl in sorted(close.items(), key=lambda x: x[1]):
        f2 = [round((cl - t).total_seconds()) for t, r, b in log if r == rid and "2f" in b]
        if not any(150 <= s <= 270 for s in f2):
            # how many other races were within 2 min of close (urgent) during [cl-210, cl-150]
            urg = sorted({r for t, r, b in log if cl - timedelta(seconds=210) <= t <= cl - timedelta(seconds=150)
                          and 0 <= (close[r] - t).total_seconds() <= 130})
            pages = [(round((cl - t).total_seconds()), r == rid, b) for t, r, b in log if cl - timedelta(seconds=230) <= t <= cl - timedelta(seconds=140)]
            print(cl.time(), "2f at", f2, "urgent races", len(urg), "pages", pages)
