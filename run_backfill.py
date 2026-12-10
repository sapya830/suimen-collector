#!/usr/bin/env python3
"""過去レースの一括バックフィル（学習データ増強用）。

番組表(B)＋競走成績(K)を指定期間ぶんダウンロードして suimen.db に投入する。
長期バックフィルを想定し、以下を備える：

  - 取得済みスキップ  … B/K が既にDBにある日は再取得しない（--force で無視）
  - レート制限        … 公式サーバへの各アクセス間に POLITE_INTERVAL_SEC の間隔
  - 失敗リトライ       … ネットワーク一時失敗を数回まで再試行
  - 進捗ログ          … 標準出力＋ backfill.log に追記、途中中断しても再開可能
  - payout も同時投入 … ingest_k が [払戻金] も入れるので別途バックフィル不要

このスクリプトは公式サイトへアクセスするため、収集機(collector)が動く
saku 本人のPC上で実行すること（lha/lhasa が必要、requirements 済み前提）。

使い方:
  python run_backfill.py --since 2025-01-01                 # その日から昨日まで
  python run_backfill.py --months 12                        # 直近12ヶ月
  python run_backfill.py 2025-01-01 2025-06-30              # 期間(両端含む)
  python run_backfill.py --months 12 --kinds K              # 結果だけ(軽い)
  python run_backfill.py --since 2025-01-01 --force         # 既存日も再取得
  python run_backfill.py --months 3 --sleep 5               # 間隔を5秒に

主なオプション:
  --since YYYY-MM-DD   開始日（終了日は既定で「昨日」）
  --months N           直近Nヶ月ぶん（--since/位置引数と排他）
  --until YYYY-MM-DD   終了日（既定: 昨日）
  --kinds BK|B|K       取得種別（既定 BK）
  --force              取得済み日もスキップせず再取得
  --sleep SEC          アクセス間隔（既定 config.POLITE_INTERVAL_SEC）
  --retries N          1アクセスあたりのリトライ回数（既定 3）
  --newest-first       新しい日から遡って取得（既定は古い日から）
"""
from __future__ import annotations

import argparse
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from collector.config import POLITE_INTERVAL_SEC
from collector.db import connect, init_db
from collector.download import fetch_text
from collector.ingest import ingest_b, ingest_k

LOG_PATH = Path(__file__).resolve().parent / "backfill.log"


def _log(msg: str) -> None:
    line = f"{datetime.now().isoformat(timespec='seconds')} {msg}"
    print(line, flush=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def _has(conn, iso: str, kind: str) -> bool:
    """その日の B(=program_entry) / K(=result) が既にDBにあるか。"""
    if kind == "B":
        sql = ("SELECT 1 FROM program_entry pe JOIN race r ON r.id=pe.race_id "
               "WHERE r.race_date=? LIMIT 1")
    else:
        sql = ("SELECT 1 FROM result rs JOIN race r ON r.id=rs.race_id "
               "WHERE r.race_date=? LIMIT 1")
    return conn.execute(sql, (iso,)).fetchone() is not None


def _fetch_with_retry(kind: str, d: date, retries: int, sleep: float):
    """fetch_text をリトライ付きで。404(=開催なし)は None を返す。"""
    last = None
    for attempt in range(1, retries + 1):
        try:
            return fetch_text(kind, d)
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            # 開催が無い日はファイル自体が無い(404) → リトライ不要
            if "404" in msg or "HTTP Error 404" in msg:
                return None
            last = e
            if attempt < retries:
                wait = sleep * attempt
                _log(f"    retry {attempt}/{retries - 1} in {wait:.0f}s ({type(e).__name__}: {e})")
                time.sleep(wait)
    raise last if last else RuntimeError("unknown fetch error")


def run(conn, d: date, kinds: str, force: bool, retries: int, sleep: float) -> tuple[int, int]:
    """1日ぶんを取得。戻り値 (投入レース数, 実ネットワークアクセス数)。"""
    iso = d.isoformat()
    total = hits = 0
    for kind in kinds:
        if not force and _has(conn, iso, kind):
            _log(f"[{kind}] {iso}: skip (既にDBにあり)")
            continue
        if hits:  # 同一日で2アクセス目の前にも間隔を空ける
            time.sleep(sleep)
        raw = _fetch_with_retry(kind, d, retries, sleep)
        hits += 1
        if raw is None:
            _log(f"[{kind}] {iso}: 開催なし/ファイル無し(skip)")
            continue
        try:
            n = ingest_b(conn, iso, raw) if kind == "B" else ingest_k(conn, iso, raw)
            total += n
            _log(f"[{kind}] {iso}: {n} races ingested")
        except Exception as e:  # noqa: BLE001
            _log(f"[{kind}] {iso}: INGEST FAILED ({type(e).__name__}: {e})")
    return total, hits


def _daterange(start: date, end: date, newest_first: bool):
    days = (end - start).days
    seq = range(days + 1)
    if newest_first:
        seq = reversed(seq)
    for i in seq:
        yield start + timedelta(days=i)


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
    p = argparse.ArgumentParser(description="過去レースの一括バックフィル")
    p.add_argument("dates", nargs="*", help="開始日 [終了日] (YYYY-MM-DD)")
    p.add_argument("--since")
    p.add_argument("--until")
    p.add_argument("--months", type=float)
    p.add_argument("--kinds", default="BK", choices=["BK", "B", "K"])
    p.add_argument("--force", action="store_true")
    p.add_argument("--sleep", type=float, default=POLITE_INTERVAL_SEC)
    p.add_argument("--retries", type=int, default=3)
    p.add_argument("--newest-first", action="store_true")
    args = p.parse_args()

    start, until = _resolve_range(args)
    conn = connect()
    init_db(conn)

    ndays = (until - start).days + 1
    _log(f"=== backfill start: {start}..{until} ({ndays}日) kinds={args.kinds} "
         f"sleep={args.sleep}s force={args.force} ===")

    t0 = time.time()
    races = hits = ok_days = 0
    try:
        for i, d in enumerate(_daterange(start, until, args.newest_first), 1):
            n, h = run(conn, d, args.kinds, args.force, args.retries, args.sleep)
            races += n
            hits += h
            if n:
                ok_days += 1
            if h:  # 次の日の取得前に間隔を空ける（skipのみの日は待たない）
                time.sleep(args.sleep)
    except KeyboardInterrupt:
        _log("!! 中断されました（再実行で続きから再開できます）")
    finally:
        conn.close()

    dt = time.time() - t0
    _log(f"=== done: {races} races / {ok_days}日投入 / {hits}アクセス / {dt/60:.1f}分 ===")


if __name__ == "__main__":
    main()
