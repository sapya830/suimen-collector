#!/usr/bin/env python3
"""候補ルールの前向き記録ランナー（購入なし）。
  python run_paper.py --loop                 # 本日、締切58秒前〜締切の間に各レースを判断・記録。5分ごとに結果突合
  python run_paper.py --race-id 123 --dry-run # 1レースの判断を表示（記録しない）
  python run_paper.py --summary               # 記録の集計
"""
import argparse, json, sqlite3, time
from datetime import date, datetime, timedelta
from collector.db import DB_PATH
from ml import paper_rule as pr
from ml import paper_win as pw  # 2026-12-09: 単勝ルールの前向き記録
try:
    from ml import paper_rule_f as pf  # 2026-12-10: 舟券太郎特徴量入りモデルの比較記録
except Exception as e:
    pf = None; print('[paper-f] import error', e, flush=True)
try:
    from ml import paper_tmq150 as pq  # 2026-12-12: TMQ-150（2連複 cross-pool、事前登録封印済み）
except Exception as e:
    pq = None; print('[paper-tmq] import error', e, flush=True)


def conn_():
    c = sqlite3.connect(DB_PATH, timeout=60); c.execute("PRAGMA busy_timeout=60000"); return c


def loop():
    c = conn_(); pr.ensure_tables(c); pw.ensure_tables(c); pr.load_models()
    if pf:
        try:
            pf.ensure_tables(c); pf.load_models()
        except Exception as e:
            print('[paper-f] disabled', e, flush=True); globals()['pf'] = None
    if pq:
        try:
            pq.ensure_tables(c)
        except Exception as e:
            print('[paper-tmq] disabled', e, flush=True); globals()['pq'] = None
    last_settle = 0.0
    print(f"[paper] start {datetime.now()}", flush=True)
    while True:
        today = date.today().isoformat()
        races = c.execute("SELECT id, close_at FROM race WHERE race_date=? AND close_at IS NOT NULL", (today,)).fetchall()
        now = datetime.now(); pending = 0
        for rid, ca in races:
            hh, mm = map(int, ca.split(":"))
            close = datetime.combine(date.today(), datetime.min.time()).replace(hour=hh, minute=mm)
            sec = (close - now).total_seconds()
            if sec > 58:
                pending += 1
            elif 0 <= sec <= 58 and not c.execute("SELECT 1 FROM paper_decisions WHERE race_id=?", (rid,)).fetchone():
                r = pr.record(c, rid)
                print(f"[paper] {now:%H:%M:%S} race {rid} T-{sec:.0f}s {r['status']} bets={len(r.get('bets', []))} {r.get('note','')}", flush=True)
            if 0 <= sec <= 58 and not c.execute("SELECT 1 FROM paper_win_decisions WHERE race_id=?", (rid,)).fetchone():
                w = pw.record(c, rid)
                print(f"[paper-win] {now:%H:%M:%S} race {rid} T-{sec:.0f}s {w['status']} bets={[(b['rule'], b['lane'], b['odds']) for b in w.get('bets', [])]}", flush=True)
            if pf and 0 <= sec <= 58 and not c.execute("SELECT 1 FROM paper_f_decisions WHERE race_id=?", (rid,)).fetchone():
                f = pf.record(c, rid)
                print(f"[paper-f] {now:%H:%M:%S} race {rid} T-{sec:.0f}s {f['status']} bets={len(f.get('bets', []))} {f.get('note','')}", flush=True)
            if pq and 0 <= sec <= 58:
                try:
                    if not c.execute("SELECT 1 FROM paper_tmq_decisions WHERE race_id=?", (rid,)).fetchone():
                        q = pq.record(c, rid)
                        print(f"[paper-tmq] {now:%H:%M:%S} race {rid} T-{sec:.0f}s {q['status']} bets={[(b['combo'], b['q_odds']) for b in q.get('bets', [])]} {q.get('note','') if q['status'] != 'ok' else ''}", flush=True)
                except Exception as e:
                    print('[paper-tmq] error', rid, e, flush=True)
        if time.monotonic() - last_settle > 300:
            try:
                n = pr.settle(c); last_settle = time.monotonic()
                if n: print(f"[paper] settled {n}", flush=True)
                n2 = pw.settle(c)
                if n2: print(f"[paper-win] settled {n2}", flush=True)
                if pf:
                    n3 = pf.settle(c)
                    if n3: print(f"[paper-f] settled {n3}", flush=True)
            except Exception as e:
                print("[paper] settle error", e, flush=True)
            if pq:
                try:
                    n4 = pq.settle(c)
                    if n4: print(f"[paper-tmq] settled {n4}", flush=True)
                except Exception as e:
                    print("[paper-tmq] settle error", e, flush=True)
        if races and pending == 0 and now > max(datetime.combine(date.today(), datetime.min.time()).replace(hour=int(ca[:2]), minute=int(ca[3:])) for _, ca in races) + timedelta(minutes=30):
            pr.settle(c); print("[paper] done", json.dumps(pr.summary(c), ensure_ascii=False), flush=True)
            pw.settle(c); print("[paper-win] done", json.dumps(pw.summary(c), ensure_ascii=False), flush=True)
            if pf:
                pf.settle(c); print("[paper-f] done", json.dumps(pf.summary(c), ensure_ascii=False), flush=True)
            if pq:
                try:
                    pq.settle(c); print("[paper-tmq] done", json.dumps(pq.summary(c), ensure_ascii=False), flush=True)
                except Exception as e:
                    print("[paper-tmq] done error", e, flush=True)
            break
        time.sleep(3)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--loop", action="store_true"); ap.add_argument("--race-id", type=int)
    ap.add_argument("--dry-run", action="store_true"); ap.add_argument("--summary", action="store_true")
    a = ap.parse_args()
    if a.loop:
        loop()
    elif a.race_id:
        c = conn_()
        r = pr.evaluate_race(c, a.race_id) if a.dry_run else pr.record(c, a.race_id)
        print(json.dumps(r, ensure_ascii=False, indent=1))
        w = pw.evaluate_race(c, a.race_id) if a.dry_run else pw.record(c, a.race_id)
        print(json.dumps({"paper_win": w}, ensure_ascii=False, indent=1))
        if pf:
            f = pf.evaluate_race(c, a.race_id) if a.dry_run else pf.record(c, a.race_id)
            print(json.dumps({"paper_f": f}, ensure_ascii=False, indent=1))
        if pq:
            q = pq.evaluate_race(c, a.race_id) if a.dry_run else pq.record(c, a.race_id)
            print(json.dumps({"paper_tmq150": q}, ensure_ascii=False, indent=1))
    elif a.summary:
        c = conn_(); pr.settle(c); print(json.dumps(pr.summary(c), ensure_ascii=False, indent=1))
        pw.settle(c); print(json.dumps({"paper_win": pw.summary(c)}, ensure_ascii=False, indent=1))
        if pf:
            pf.settle(c); print(json.dumps({"paper_f": pf.summary(c)}, ensure_ascii=False, indent=1))
        if pq:
            pq.settle(c); print(json.dumps({"paper_tmq150": pq.summary(c)}, ensure_ascii=False, indent=1))
