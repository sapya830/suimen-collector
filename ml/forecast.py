"""フォワード検証: レース前の予想を記録し、結果確定後に突合して前向きの精度を測る。

バックテスト(過去への当てはめ)と違い、これは「結果が出る前に記録した予想」を
後から実測と突合する。真の前向き(out-of-sample)検証で、身内公開時の透明性の土台。

- log_forecast : そのレースの予想(本命艇・1着確率・本線3連単)を forecast に記録。
                 既に結果があるレースは記録しない(=前向きでないため)。
- match_pending: 結果が出たのに未突合の forecast を、実測で更新(本命的中/3連単的中/払戻)。
- summary      : 直近N日の 本命的中率・3連単(本線)的中率・フラット回収率 を集計＋直近明細。

注意: モデルは黒字化未実証(回収率≈0.80)。このダッシュボードはそれを前向きに
      可視化するためのもので、勝ちを保証するものではない。
"""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS forecast (
  race_id       INTEGER PRIMARY KEY REFERENCES race(id) ON DELETE CASCADE,
  made_at       TEXT,          -- 予想を記録した時刻(結果前)
  stage         TEXT,          -- pre / post
  top1_lane     INTEGER,       -- 本命(1着確率最大)の艇
  top1_prob     REAL,          -- その1着確率
  top_combo     TEXT,          -- 本線の3連単(モデル確率最大)
  top_combo_prob REAL,
  -- 突合後に埋まる
  matched_at    TEXT,
  win_lane      INTEGER,       -- 実際の1着艇
  is_win        INTEGER,       -- 本命が的中(1/0)
  win_combo     TEXT,          -- 実際の3連単
  hit_combo     INTEGER,       -- 本線3連単が的中(1/0)
  payout        INTEGER,       -- 本線が的中した時の払戻(100円あたり)。外れは0
  posted        INTEGER DEFAULT 0  -- 的中速報をDiscordに投稿済みか
);
"""


def init_forecast(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    try:
        conn.execute("ALTER TABLE forecast ADD COLUMN posted INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    conn.commit()


def post_results(conn, webhook_url: str) -> int:
    """結果を突合し、未投稿の的中(本命 or 本線)を的中速報Webhookに投稿。戻り値=投稿数。"""
    from ml.alerts import send_discord
    match_pending(conn)
    rows = conn.execute(
        """SELECT f.race_id, f.top1_lane, f.win_lane, f.is_win, f.top_combo,
                  f.win_combo, f.hit_combo, f.payout, r.race_no, v.name AS venue
           FROM forecast f JOIN race r ON r.id=f.race_id JOIN venue v ON v.jcd=r.jcd
           WHERE f.is_win IS NOT NULL AND (f.posted IS NULL OR f.posted=0)""").fetchall()
    sent = 0
    for r in rows:
        conn.execute("UPDATE forecast SET posted=1 WHERE race_id=?", (r["race_id"],))
        if not (r["is_win"] or r["hit_combo"]):
            continue  # 外れは的中速報に流さない(ダッシュボードには残る)
        tags = []
        if r["is_win"]:
            tags.append(f"本命{r['top1_lane']}号艇的中")
        if r["hit_combo"]:
            tags.append(f"本線{r['top_combo']}的中 {r['payout']:,}円")
        embed = {"embeds": [{
            "title": f"🎯 {r['venue']}{r['race_no']}R 的中",
            "description": " ／ ".join(tags),
            "color": 0xf1c40f,
            "fields": [{"name": "結果", "value":
                        f"1着 {r['win_lane']}号艇 ／ 3連単 {r['win_combo'] or '-'}", "inline": False}],
            "footer": {"text": "※AI予想の記録に対する実測結果。参考情報です。"},
        }]}
        try:
            send_discord(webhook_url, embed)
            sent += 1
        except Exception:
            pass
    conn.commit()
    return sent


def log_forecast(conn, race_id: int, stage: str = "pre", models_dir: str = "ml/models") -> bool:
    """レース前の予想を記録。結果既出/既記録/予測不可なら False。"""
    init_forecast(conn)
    if conn.execute("SELECT 1 FROM forecast WHERE race_id=?", (race_id,)).fetchone():
        return False
    # 結果が既にあるレースは「前向き」でないので記録しない
    if conn.execute("SELECT 1 FROM result WHERE race_id=? AND rank='01' LIMIT 1",
                    (race_id,)).fetchone():
        return False
    from ml.predict import predict_win_probs
    from ml.trifecta import trifecta_probs
    import numpy as np
    wp = predict_win_probs(conn, race_id, stage, models_dir)
    if wp is None:
        return False
    p = wp.sort_values("lane")["p"].to_numpy()
    top1_lane = int(p.argmax()) + 1
    top1_prob = float(p.max())
    combos, tri = trifecta_probs(p)
    ti = int(np.argmax(tri))
    conn.execute(
        """INSERT INTO forecast(race_id,made_at,stage,top1_lane,top1_prob,top_combo,top_combo_prob)
           VALUES(?,?,?,?,?,?,?)""",
        (race_id, datetime.now(timezone.utc).isoformat(), stage, top1_lane,
         round(top1_prob, 4), combos[ti], round(float(tri[ti]), 4)))
    conn.commit()
    return True


def match_pending(conn) -> int:
    """結果が出た未突合forecastを突合。戻り値=更新件数。"""
    init_forecast(conn)
    rows = conn.execute(
        "SELECT race_id, top1_lane, top_combo FROM forecast WHERE is_win IS NULL").fetchall()
    n = 0
    for r in rows:
        rid = r["race_id"] if isinstance(r, sqlite3.Row) else r[0]
        top1 = r["top1_lane"] if isinstance(r, sqlite3.Row) else r[1]
        tcombo = r["top_combo"] if isinstance(r, sqlite3.Row) else r[2]
        win = conn.execute(
            "SELECT lane FROM result WHERE race_id=? AND rank='01' LIMIT 1", (rid,)).fetchone()
        if not win:
            continue
        win_lane = win[0]
        pay = conn.execute(
            "SELECT combo, amount FROM payout WHERE race_id=? AND bet_type='3t'", (rid,)).fetchone()
        win_combo = pay[0] if pay else None
        amount = pay[1] if pay else None
        hit = 1 if (win_combo and tcombo == win_combo) else 0
        conn.execute(
            """UPDATE forecast SET matched_at=?, win_lane=?, is_win=?, win_combo=?,
               hit_combo=?, payout=? WHERE race_id=?""",
            (datetime.now(timezone.utc).isoformat(), win_lane,
             1 if win_lane == top1 else 0, win_combo, hit,
             (amount if hit else 0) if amount is not None else 0, rid))
        n += 1
    conn.commit()
    return n


def summary(conn, days: int = 30, limit: int = 30, match: bool = True) -> dict:
    """直近N日の前向き成績を集計。match=True なら突合も走らせる（API の GET は match=False、2026-12-13）。"""
    if match:
        match_pending(conn)
    since = (date.today() - timedelta(days=days)).isoformat()
    rows = conn.execute(
        """SELECT f.*, r.race_date, r.race_no, v.name AS venue
           FROM forecast f JOIN race r ON r.id=f.race_id JOIN venue v ON v.jcd=r.jcd
           WHERE r.race_date >= ? AND f.is_win IS NOT NULL
           ORDER BY r.race_date DESC, r.race_no DESC""", (since,)).fetchall()
    n = len(rows)
    if n == 0:
        return {"days": days, "n": 0, "pending": _pending_count(conn),
                "honmei_hit": None, "trifecta_hit": None, "roi": None, "recent": []}
    wins = sum(r["is_win"] for r in rows)
    hits = sum(r["hit_combo"] for r in rows)
    ret = sum(r["payout"] for r in rows)
    roi = ret / (100 * n)
    recent = [{
        "date": r["race_date"], "venue": r["venue"], "rno": r["race_no"],
        "top1": r["top1_lane"], "win_lane": r["win_lane"], "is_win": r["is_win"],
        "top_combo": r["top_combo"], "win_combo": r["win_combo"],
        "hit": r["hit_combo"], "payout": r["payout"],
    } for r in rows[:limit]]
    return {"days": days, "n": n, "pending": _pending_count(conn),
            "honmei_hit": round(wins / n, 4), "trifecta_hit": round(hits / n, 4),
            "roi": round(roi, 4), "returns": ret, "bets": 100 * n, "recent": recent}


def _pending_count(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM forecast WHERE is_win IS NULL").fetchone()[0]
