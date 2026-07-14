#!/usr/bin/env python3
"""直前情報（展示T・展示ST・展示進入・チルト・水面気象）の一括修復。

指定日の全レースについて、DBの直前情報が欠損・不完全なものだけを
公式beforeinfoページから取得し直して保存する。
公式ページは過去日でも公開されているため、遡っての修復が可能。

使い方:
  python run_backfill_before.py 2026-07-12              # 単日
  python run_backfill_before.py 2026-07-10 2026-07-12   # 期間(両端含む)
  python run_backfill_before.py 2026-07-12 --force      # 完全でも全レース取り直し

取得は POLITE_INTERVAL_SEC(既定3秒) 間隔で行うため、
1日ぶん(150-190レース)で約10-15分かかる。既に完全なレースはスキップ。
"""
from __future__ import annotations

import sys
from datetime import date, timedelta

from collector.db import connect
from collector.realtime import snapshot_before


def backfill(conn, d: date, force: bool = False) -> None:
    iso = d.isoformat()
    hd = d.strftime("%Y%m%d")
    races = conn.execute(
        """SELECT r.id, r.jcd, v.name AS venue, r.race_no,
                  (SELECT COUNT(*) FROM before_entry be
                   WHERE be.race_id=r.id AND be.exhibition IS NOT NULL) AS filled
           FROM race r JOIN venue v ON v.jcd=r.jcd
           WHERE r.race_date=? ORDER BY r.jcd, r.race_no""", (iso,)).fetchall()
    if not races:
        print(f"[{iso}] レースなし(先に run_batch.py {iso} B を実行)")
        return
    targets = [r for r in races if force or r["filled"] < 6]
    print(f"[{iso}] 全{len(races)}レース中 {len(targets)}レースを修復対象"
          f"(展示6艇そろい済み {len(races)-len(targets)} はスキップ)")
    fixed = failed = 0
    for i, r in enumerate(targets, 1):
        try:
            n = snapshot_before(conn, r["id"], r["jcd"], r["race_no"], hd)
            fixed += 1
            print(f"  ({i}/{len(targets)}) {r['venue']} {r['race_no']}R -> 展示{n}艇")
        except Exception as e:
            failed += 1
            print(f"  ({i}/{len(targets)}) {r['venue']} {r['race_no']}R -> 失敗 ({e})")
    print(f"[{iso}] 完了: 修復{fixed} / 失敗{failed}")


def main(argv: list[str]) -> None:
    force = "--force" in argv
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print(__doc__)
        return
    conn = connect()
    d1 = date.fromisoformat(args[0])
    d2 = date.fromisoformat(args[1]) if len(args) >= 2 else d1
    d = d1
    while d <= d2:
        backfill(conn, d, force=force)
        d += timedelta(days=1)
    conn.close()


if __name__ == "__main__":
    main(sys.argv[1:])
