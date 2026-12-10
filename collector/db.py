"""SQLite接続・スキーマ初期化・共通upsert。

本番でPostgreSQLへ移す場合は db/schema_postgres.sql を使い、
接続部分だけ psycopg に差し替える（SQLは概ね共通）。
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from .config import VENUES

DB_PATH = os.environ.get("SUIMEN_DB", str(Path(__file__).resolve().parent.parent / "suimen.db"))
SCHEMA = Path(__file__).resolve().parent.parent / "db" / "schema_sqlite.sql"


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    # 既存DBへの追加カラム（CREATE TABLE IF NOT EXISTS では足されないため個別に）
    for stmt in ("ALTER TABLE result ADD COLUMN kimarite TEXT",):
        try:
            conn.execute(stmt)
        except sqlite3.OperationalError:
            pass  # 既に存在
    conn.executemany(
        "INSERT OR IGNORE INTO venue(jcd, name) VALUES(?, ?)",
        list(VENUES.items()),
    )
    conn.commit()


def upsert_race(conn: sqlite3.Connection, race_date: str, jcd: int, race_no: int,
                grade_class=None, distance_m=None, pit_fixed=False, close_at=None) -> int:
    """race を natural key で upsert し race_id を返す（冪等）。"""
    cur = conn.execute(
        """INSERT INTO race(race_date, jcd, race_no, grade_class, distance_m, pit_fixed, close_at)
           VALUES(?,?,?,?,?,?,?)
           ON CONFLICT(race_date, jcd, race_no) DO UPDATE SET
             grade_class=COALESCE(excluded.grade_class, race.grade_class),
             distance_m =COALESCE(excluded.distance_m,  race.distance_m),
             pit_fixed  =excluded.pit_fixed,
             close_at   =COALESCE(excluded.close_at,    race.close_at)
        """,
        (race_date, jcd, race_no, grade_class, distance_m, 1 if pit_fixed else 0, close_at),
    )
    _ = cur
    row = conn.execute(
        "SELECT id FROM race WHERE race_date=? AND jcd=? AND race_no=?",
        (race_date, jcd, race_no),
    ).fetchone()
    return int(row["id"])
