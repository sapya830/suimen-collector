"""API 共通部品（2026-12-13 レビュー対応で追加）。表示専用。

- connect(): collector.db.connect に busy_timeout を足したもの。収集の書き込み中でも
  即「database is locked」にせず最大5秒待つ（DB は WAL 運用）。
- board_meta(): オッズ板の鮮度・点数。締切前で取得から5分超の板、点数が欠けた板は
  EV の判断材料にしない（saku 承認 2026-12-13: 古い板＝締切前で5分超）。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from collector.db import connect as _connect

BUSY_TIMEOUT_MS = 5000
STALE_SEC = 300
EXPECTED_CELLS = {"3t": 120, "3f": 20, "2t": 30, "2f": 15, "k": 15, "win": 6, "place": 6}
JST = timezone(timedelta(hours=9))


def connect():
    conn = _connect()
    conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    return conn


def _parse_ts(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        t = datetime.fromisoformat(s)
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)   # odds_ts.fetched_at は UTC


def close_dt(race_date: str | None, close_at: str | None) -> datetime | None:
    if not race_date or not close_at:
        return None
    try:
        hh, mm = close_at.split(":")[:2]
        return datetime.fromisoformat(race_date).replace(hour=int(hh), minute=int(mm), tzinfo=JST)
    except (ValueError, TypeError):
        return None


def board_meta(conn, race_id: int, bet_type: str, race_date: str | None, close_at: str | None,
               now: datetime | None = None) -> dict:
    """最新板の取得時刻・点数・鮮度。usable=False の板は EV 表示に使わない。"""
    row = conn.execute(
        """SELECT fetched_at, COUNT(odds) FROM odds_ts
           WHERE race_id=? AND bet_type=?
             AND fetched_at=(SELECT MAX(fetched_at) FROM odds_ts WHERE race_id=? AND bet_type=?)""",
        (race_id, bet_type, race_id, bet_type)).fetchone()
    fetched_at, n = (row[0], int(row[1] or 0)) if row and row[0] else (None, 0)
    now = now or datetime.now(timezone.utc)
    ft, cd = _parse_ts(fetched_at), close_dt(race_date, close_at)
    age = round((now - ft).total_seconds()) if ft else None
    closed = bool(cd and now >= cd)
    expected = EXPECTED_CELLS.get(bet_type)
    stale = bool(ft and not closed and age is not None and age > STALE_SEC)
    incomplete = bool(expected and n < expected)
    reasons = []
    if not ft:
        reasons.append("オッズ未取得")
    if stale:
        reasons.append(f"板が古い（{age // 60}分前の取得）")
    if ft and incomplete:
        reasons.append(f"点数が欠けている（{n}/{expected}点）")
    return {"bet_type": bet_type, "fetched_at": fetched_at, "n": n, "expected": expected,
            "age_sec": age, "closed": closed, "stale": stale, "incomplete": incomplete,
            "usable": bool(ft) and not stale and not incomplete, "reasons": reasons}
