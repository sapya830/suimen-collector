#!/usr/bin/env python3
"""COMBO-Q8 Phase 0 の前向き記録ランナー（購入なし・買い目なし）。run_paper.py とは別プロセス。
  python run_paper_combo_q8.py --loop                  # 本日（開始日 2026-12-15 以降のみ）、締切58秒前〜締切に各レースを記録
  python run_paper_combo_q8.py --race-id 123 --dry-run # 1レースの判定を表示（記録しない）
  python run_paper_combo_q8.py --summary [--date D]    # 件数・欠測率だけを表示（回収率・的中率は出さない）
"""
import argparse, json, sqlite3, time
from datetime import date, datetime, timedelta
from collector.db import DB_PATH
from ml import paper_combo_q8 as cq


def conn_():
    c = sqlite3.connect(DB_PATH, timeout=60); c.execute("PRAGMA busy_timeout=60000"); return c


def loop():
    today = date.today().isoformat()
    if today < cq.RULE["start_date"]:
        print(f"[combo-q8] {today} は記録開始日 {cq.RULE['start_date']} より前なので何もしない", flush=True)
        return
    c = conn_(); cq.ensure_tables(c)
    print(f"[combo-q8] start {datetime.now()} model_sha={cq.model_sha()[:12]} code_sha={cq.code_sha()[:12]}", flush=True)
    while True:
        races = c.execute("SELECT id, close_at FROM race WHERE race_date=? AND close_at IS NOT NULL", (today,)).fetchall()
        now = datetime.now(); pending = 0
        base = datetime.combine(date.today(), datetime.min.time())
        for rid, ca in races:
            hh, mm = map(int, ca.split(":"))
            sec = (base.replace(hour=hh, minute=mm) - now).total_seconds()
            if sec > 58:
                pending += 1
            elif 0 <= sec <= 58 and not c.execute("SELECT 1 FROM combo_q8_snap WHERE race_id=?", (rid,)).fetchone():
                try:
                    r = cq.record(c, rid)
                    print(f"[combo-q8] {now:%H:%M:%S} race {rid} T-{sec:.0f}s {r['status']} {r['note']}", flush=True)
                except Exception as e:
                    print("[combo-q8] error", rid, e, flush=True)
        if races and pending == 0 and now > max(base.replace(hour=int(ca[:2]), minute=int(ca[3:])) for _, ca in races) + timedelta(minutes=5):
            print("[combo-q8] done", json.dumps(cq.summary(c, today), ensure_ascii=False), flush=True)
            break
        time.sleep(3)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--loop", action="store_true"); ap.add_argument("--race-id", type=int)
    ap.add_argument("--dry-run", action="store_true"); ap.add_argument("--summary", action="store_true")
    ap.add_argument("--date")
    a = ap.parse_args()
    if a.loop:
        loop()
    elif a.race_id:
        c = conn_()
        print(json.dumps(cq.evaluate_race(c, a.race_id), ensure_ascii=False, default=str))
    elif a.summary:
        c = conn_(); cq.ensure_tables(c)
        print(json.dumps(cq.summary(c, a.date), ensure_ascii=False))
