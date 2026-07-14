#!/usr/bin/env python3
"""レーサー期別成績（ファン手帳）の取込エントリポイント。

使い方:
  python run_fan.py            # 最新の期を自動選択して取込
  python run_fan.py fan2604    # 期を指定して取込

半年に1回（前期5月/後期11月適用の少し前）に実行すれば十分。
cron例（毎月1日に最新を確認・取込）:
  0 6 1 * *  cd /path && python run_fan.py
"""
from __future__ import annotations

import sys

from collector.db import connect, init_db
from collector.download_fan import fetch_latest_fan, download_fan
from collector.download import decompress
from collector.ingest import ingest_fan


def main(argv: list[str]) -> None:
    conn = connect()
    init_db(conn)
    if argv:
        name = argv[0]
        raw = decompress(download_fan(name))
    else:
        name, raw = fetch_latest_fan()
    n = ingest_fan(conn, raw, name)
    print(f"[FAN] {name}: {n} racers ingested")
    conn.close()


if __name__ == "__main__":
    main(sys.argv[1:])
