#!/usr/bin/env python3
"""過去日の未取得オッズ板・直前情報を後追い取得するキャッチアップ・ランナー。

scheduler（start.py）は起動日のレースしか収集しないため、前日以前に
取りこぼした「確定オッズ板」「直前情報(展示T/ST)」は自動では埋まらない。
このランナーは過去日レンジを走査し、未取得のレースだけ公式の過去日ページから
後追い取得して DB(odds_ts / before_entry・before_info) を埋める。

取得できるもの / できないもの
  ✅ 確定オッズ板   … 公式レースページは過去日も残るため確定オッズを取得可
  ✅ 直前情報(展示) … 同上（展示T・展示ST・展示進入・水面気象）
  ❌ 締切前オッズの「推移(時系列)」… 時刻が過ぎたら復元不可。ここでは確定板のみ。

特徴
  - 取得済みスキップ … odds_ts(3t) / before_entry(展示) が既にあるレースは飛ばす
  - レート制限       … realtime._polite_get が POLITE_INTERVAL_SEC を内蔵で担保
  - 進捗ログ         … catchup.log に追記、途中中断しても再実行で続きから
  - 券種             … 既定は 3t（モデル/EVが使う）。--all-bet-types で全7券種

公式サイトへアクセスするため、収集機が動く本人のPCで実行すること。

使い方:
  python run_catchup.py --since 2026-06-01                 # その日から昨日まで
  python run_catchup.py --months 3                         # 直近3ヶ月
  python run_catchup.py 2026-06-01 2026-06-30              # 期間(両端含む)
  python run_catchup.py --since 2026-06-01 --before-only   # 直前情報だけ
  python run_catchup.py --since 2026-06-01 --odds-only     # オッズ板だけ
  python run_catchup.py --since 2026-06-01 --all-bet-types # オッズ全7券種
  python run_catchup.py --since 2026-06-01 --force         # 取得済みも再取得
"""
from __future__ import annotations

import argparse
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from collector.db import connect, init_db
from collector.realtime import snapshot_race, snapshot_before, DEFAULT_BET_TYPES

LOG_PATH = Path(__file__).resolve().parent / "catchup.log"


def _log(msg: str) -> None:
    line = f"{datetime.now().isoformat(timespec='seconds')} {msg}"
    print(line, flush=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def _has_odds(conn, rid: int, bet_type: str = "3t") -> bool:
    return conn.execute(
        "SELECT 1 FROM odds_ts WHERE race_id=? AND bet_type=? LIMIT 1",
        (rid, bet_type)).fetchone() is not None


def _has_before(conn, rid: int) -> bool:
    return conn.execute(
        "SELECT 1 FROM before_entry WHERE race_id=? AND exhibition IS NOT NULL LIMIT 1",
        (rid,)).fetchone() is not None


def catchup_race(conn, rid, jcd, rno, rdate, *, do_odds, do_before,
                 bet_types, force, retries) -> list[str]:
    hd = rdate.replace("-", "")
    got: list[str] = []

    if do_before and (force or not _has_before(conn, rid)):
        for attempt in range(1, retries + 1):
            try:
                n = snapshot_before(conn, rid, jcd, rno, hd)
                got.append(f"before:{n}艇")
                break
            except Exception as e:  # noqa: BLE001
                if attempt < retries:
                    time.sleep(2 * attempt)
                else:
                    _log(f"    [before] {jcd:02d} {rno}R {rdate} 取得失敗 ({e})")

    if do_odds and (force or not _has_odds(conn, rid, bet_types[0])):
        for attempt in range(1, retries + 1):
            try:
                res = snapshot_race(conn, rid, jcd, rno, hd, bet_types=bet_types)
                got.append(f"odds:{sum(res.values())}")
                break
            except Exception as e:  # noqa: BLE001
                if attempt < retries:
                    time.sleep(2 * attempt)
                else:
                    _log(f"    [odds] {jcd:02d} {rno}R {rdate} 取得失敗 ({e})")
    return got


def _resolve_range(args) -> tuple[date, date]:
    until = date.fromisoformat(args.until) if args.until else date.today() - timedelta(days=1)
    if args.months is not None:
        start = until - timedelta(days=int(round(args.months * 30.4)))
    elif args.since:
        start = date.fromisoformat(args.since)
    elif args.dates:
        start = date.fromisoformat(args.dates[0])
        if len(args.dates) >= 2:
            until = date.fromisoformat(args.dates[1])
    else:
        raise SystemExit("開始指定が必要: --since / --months / 位置引数(YYYY-MM-DD)")
    if start > until:
        raise SystemExit(f"開始日 {start} が終了日 {until} より後です")
    return start, until


def main() -> None:
    p = argparse.ArgumentParser(description="過去日のオッズ板・直前情報キャッチアップ")
    p.add_argument("dates", nargs="*", help="開始日 [終了日] (YYYY-MM-DD)")
    p.add_argument("--since")
    p.add_argument("--until")
    p.add_argument("--months", type=float)
    p.add_argument("--odds-only", action="store_true")
    p.add_argument("--before-only", action="store_true")
    p.add_argument("--all-bet-types", action="store_true",
                   help="オッズを全7券種取得（既定は3tのみ）")
    p.add_argument("--force", action="store_true")
    p.add_argument("--retries", type=int, default=3)
    p.add_argument("--sleep", type=float, default=None,
                   help="公式アクセス間隔(秒)を上書き。既定は config の3秒。"
                        "詰めるほど速いが公式サーバ負荷・規約リスクが上がる")
    args = p.parse_args()

    # アクセス間隔の上書き（realtime._polite_get が参照するモジュール変数を書き換える）
    if args.sleep is not None:
        import collector.realtime as _rt
        _rt.POLITE_INTERVAL_SEC = args.sleep
        if args.sleep < 1.0:
            _log(f"⚠ アクセス間隔 {args.sleep}s は攻めすぎ注意（公式負荷・規約）。")

    do_odds = not args.before_only
    do_before = not args.odds_only
    bet_types = DEFAULT_BET_TYPES if args.all_bet_types else ("3t",)

    start, until = _resolve_range(args)
    conn = connect()
    init_db(conn)
    rows = conn.execute(
        """SELECT id, jcd, race_no, race_date FROM race
           WHERE race_date BETWEEN ? AND ?
           ORDER BY race_date, jcd, race_no""",
        (start.isoformat(), until.isoformat())).fetchall()

    _log(f"=== catchup start: {start}..{until} races={len(rows)} "
         f"odds={do_odds}({','.join(bet_types)}) before={do_before} force={args.force} ===")

    t0 = time.time()
    filled = skipped = 0
    try:
        for r in rows:
            rid, jcd, rno, rdate = r["id"], r["jcd"], r["race_no"], r["race_date"]
            # 両方すでに揃っていれば通信せずスキップ
            if not args.force:
                need_o = do_odds and not _has_odds(conn, rid, bet_types[0])
                need_b = do_before and not _has_before(conn, rid)
                if not need_o and not need_b:
                    skipped += 1
                    continue
            got = catchup_race(conn, rid, jcd, rno, rdate,
                               do_odds=do_odds, do_before=do_before,
                               bet_types=bet_types, force=args.force, retries=args.retries)
            if got:
                filled += 1
                _log(f"[fill] {jcd:02d} {rno}R {rdate}  {' '.join(got)}")
    except KeyboardInterrupt:
        _log("!! 中断されました（再実行で続きから再開できます）")
    finally:
        conn.close()

    dt = time.time() - t0
    _log(f"=== done: {filled}レース取得 / {skipped}スキップ / {dt/60:.1f}分 ===")


if __name__ == "__main__":
    main()
