#!/usr/bin/env python3
"""確定払戻金(3連単/3連複/2連単/2連複)の一括バックフィル。

競走成績(K)ファイルの [払戻金] サマリから確定払戻を取り込み、payout
テーブルへ保存する。既に結果(result)がDBにある日でも、旧バージョンでは
払戻を保存していなかったため、このスクリプトで遡って補完できる。

使い方:
  python run_backfill_payout.py 2026-07-11               # 単日
  python run_backfill_payout.py 2026-07-01 2026-07-12    # 期間(両端含む)
  python run_backfill_payout.py --all                    # DBにある全race_date
  python run_backfill_payout.py 2026-07-11 --force       # 既存払戻も上書き

Kファイルは過去日でも公開されているため遡って取得できる。
既に払戻が入っている日はスキップ(--force で再取得)。
"""
from __future__ import annotations

import sys
from datetime import date, timedelta

from collector.db import connect
from collector.download import fetch_text
from collector.parse_k import parse_k_bytes


def _race_id(conn, iso: str, jcd: int, race_no: int) -> int | None:
    row = conn.execute(
        "SELECT id FROM race WHERE race_date=? AND jcd=? AND race_no=?",
        (iso, jcd, race_no),
    ).fetchone()
    return row["id"] if row else None


def backfill(conn, d: date, force: bool = False) -> None:
    iso = d.isoformat()
    have = conn.execute(
        "SELECT COUNT(*) AS n FROM payout p JOIN race r ON r.id=p.race_id "
        "WHERE r.race_date=?", (iso,)).fetchone()["n"]
    if have and not force:
        print(f"[{iso}] 既に払戻 {have} 件あり。スキップ(--force で再取得)")
        return
    try:
        raw = fetch_text("K", d)
    except Exception as e:
        print(f"[{iso}] Kファイル取得失敗: {e}")
        return

    venues = parse_k_bytes(raw)
    saved = missing = 0
    for v in venues:
        for race_no, cols in v.payouts.items():
            rid = _race_id(conn, iso, v.jcd, race_no)
            if rid is None:
                missing += 1
                continue
            for bt, (combo, amount) in cols.items():
                conn.execute(
                    """INSERT INTO payout(race_id,bet_type,combo,amount)
                       VALUES(?,?,?,?)
                       ON CONFLICT(race_id,bet_type) DO UPDATE SET
                        combo=excluded.combo,amount=excluded.amount""",
                    (rid, bt, combo, amount),
                )
                saved += 1
    conn.commit()
    print(f"[{iso}] 払戻 {saved} 件保存"
          + (f" / DBに未登録のレース {missing} 件はスキップ" if missing else ""))


def _all_dates(conn) -> list[date]:
    rows = conn.execute(
        "SELECT DISTINCT race_date FROM race ORDER BY race_date").fetchall()
    return [date.fromisoformat(r["race_date"]) for r in rows]


def main(argv: list[str]) -> None:
    force = "--force" in argv
    do_all = "--all" in argv
    args = [a for a in argv if not a.startswith("--")]
    if not args and not do_all:
        print(__doc__)
        return
    conn = connect()
    if do_all:
        dates = _all_dates(conn)
        print(f"DBにある {len(dates)} 日ぶんを対象にします")
        for d in dates:
            backfill(conn, d, force=force)
    else:
        d1 = date.fromisoformat(args[0])
        d2 = date.fromisoformat(args[1]) if len(args) >= 2 else d1
        d = d1
        while d <= d2:
            backfill(conn, d, force=force)
            d += timedelta(days=1)
    conn.close()


if __name__ == "__main__":
    main(sys.argv[1:])
