#!/usr/bin/env python3
"""バッチ層エントリポイント：指定日のB/Kをダウンロード→DB投入。

使い方:
  python run_batch.py 2026-07-05          # B,K 両方
  python run_batch.py 2026-07-05 B        # 番組表のみ
  python run_batch.py 2026-07-05 K        # 競走成績のみ
  python run_batch.py 2026-07-01 2026-07-05   # 期間(両端含む)

cron例（毎日 23:30 に前日の結果を取得）:
  30 23 * * *  cd /path && python run_batch.py $(date -d yesterday +\\%F) K
"""
from __future__ import annotations

import sys
from datetime import date, timedelta

from collector.db import connect, init_db
from collector.download import fetch_text
from collector.ingest import ingest_b, ingest_k


def run_one(conn, d: date, kinds: str) -> None:
    iso = d.isoformat()
    if "B" in kinds:
        try:
            n = ingest_b(conn, iso, fetch_text("B", d))
            print(f"[B] {iso}: {n} races ingested")
        except Exception as e:
            print(f"[B] {iso}: skip ({e})")
    if "K" in kinds:
        try:
            n = ingest_k(conn, iso, fetch_text("K", d))
            print(f"[K] {iso}: {n} races ingested")
        except Exception as e:
            print(f"[K] {iso}: skip ({e})")


def main(argv: list[str]) -> None:
    if not argv:
        print(__doc__)
        return
    conn = connect()
    conn.execute("PRAGMA busy_timeout=120000")  # 収集と同時実行で database is locked になるのを防ぐ(2026-12-10)
    init_db(conn)
    # 期間指定 or 単日
    try:
        d1 = date.fromisoformat(argv[0])
    except ValueError:
        print("日付は YYYY-MM-DD 形式で")
        return
    if len(argv) >= 2 and argv[1][:4].isdigit():
        d2 = date.fromisoformat(argv[1])
        kinds = argv[2] if len(argv) >= 3 else "BK"
        d = d1
        while d <= d2:
            run_one(conn, d, kinds)
            d += timedelta(days=1)
    else:
        kinds = argv[1] if len(argv) >= 2 else "BK"
        run_one(conn, d1, kinds)
    conn.close()


if __name__ == "__main__":
    main(sys.argv[1:])
