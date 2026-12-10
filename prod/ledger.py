"""判断ログ。本番DB(suimen.db)とは別の prod/live.db に記録する。
状態（当日の使用額・連敗数）はログから毎回算出し、別の状態ファイルは持たない。"""
from __future__ import annotations
import json, sqlite3
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from .rules import Config, Decision, State

DB_PATH = Path(__file__).resolve().parent / "live.db"
DDL = """
CREATE TABLE IF NOT EXISTS live_decisions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  race_id INTEGER NOT NULL, race_date TEXT NOT NULL, decided_at TEXT NOT NULL,
  status TEXT NOT NULL, reasons TEXT, n_candidates INTEGER, n_passed INTEGER,
  stake_total INTEGER NOT NULL DEFAULT 0, signals TEXT,
  config_hash TEXT, model_name TEXT, state_before TEXT,
  settled_at TEXT, hit INTEGER, payout INTEGER,
  UNIQUE (race_id));
"""


def connect(path: Path | str = DB_PATH) -> sqlite3.Connection:
    c = sqlite3.connect(str(path), timeout=30)
    c.execute("PRAGMA busy_timeout=30000")
    c.executescript(DDL)
    return c


def current_state(conn, race_date: str) -> State:
    spent = conn.execute("SELECT COALESCE(SUM(stake_total),0) FROM live_decisions WHERE race_date=?",
                         (race_date,)).fetchone()[0]
    # 連敗: 当日、シグナルを出して確定したレースを新しい順に見て、的中までの不的中数
    streak = 0
    for (hit,) in conn.execute("""SELECT hit FROM live_decisions
            WHERE race_date=? AND stake_total>0 AND settled_at IS NOT NULL
            ORDER BY decided_at DESC, id DESC""", (race_date,)):
        if hit:
            break
        streak += 1
    return State(race_date=race_date, spent_yen=int(spent), consecutive_losses=streak)


def already_decided(conn, race_id: int) -> bool:
    return conn.execute("SELECT 1 FROM live_decisions WHERE race_id=?", (race_id,)).fetchone() is not None


def record(conn, race_id: int, cfg: Config, state: State, d: Decision, now: datetime | None = None) -> None:
    now = now or datetime.now()
    conn.execute("""INSERT INTO live_decisions (race_id, race_date, decided_at, status, reasons,
            n_candidates, n_passed, stake_total, signals, config_hash, model_name, state_before)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                 (race_id, state.race_date, now.isoformat(timespec="seconds"), d.status,
                  json.dumps(d.reasons, ensure_ascii=False), d.n_candidates, d.n_passed,
                  sum(s["stake"] for s in d.signals), json.dumps(d.signals, ensure_ascii=False),
                  cfg.hash, cfg.model_name, json.dumps(asdict(state), ensure_ascii=False)))
    conn.commit()


def settle(conn, race_id: int, winning: dict, now: datetime | None = None) -> None:
    """winning: {bet_type: (combo, 100円あたり払戻)}。シグナル無しのレースも確定済みにする。"""
    row = conn.execute("SELECT signals FROM live_decisions WHERE race_id=? AND settled_at IS NULL",
                       (race_id,)).fetchone()
    if not row:
        return
    hit, payout = 0, 0
    for s in json.loads(row[0] or "[]"):
        w = winning.get(s["bet_type"])
        if w and str(w[0]) == s["combo"]:
            hit = 1; payout += int(w[1]) * s["stake"] // 100
    now = now or datetime.now()
    conn.execute("UPDATE live_decisions SET settled_at=?, hit=?, payout=? WHERE race_id=?",
                 (now.isoformat(timespec="seconds"), hit, payout, race_id))
    conn.commit()
