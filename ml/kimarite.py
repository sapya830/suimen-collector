"""会場別・決まり手の経験率（AI展開予想の土台）。

決まり手(逃げ/差し/まくり/まくり差し/抜き/恵まれ)は「どのコースがどう勝つか」。
K成績の kimarite（1着行に格納）を会場ごとに集計して2種類の率を出す:

  venue_avg[c][K] = その会場で「コースc が 決まり手K で勝った」割合（＝場平均）
                  = count(1着コース=c かつ kim=K) / 全確定レース数
  cond[c][K]      = P(K | コースc が勝つ) = count(1着コース=c かつ kim=K) / count(1着コース=c)

「今レース」の展開予想は、モデルの1着確率 p_i(コースc) と cond[c][K] を掛けて出す:
  今レース(艇i, K) = p_i × cond[c][K]
「場平均」はそのまま venue_avg[c][K]。

kimarite が未取込(全NULL)なら n_races=0 を返し、呼び出し側は「データ不足」を表示する。
"""
from __future__ import annotations

import sqlite3

# 表示順（存在するものだけ使う）
KIMARITE_ORDER = ["逃げ", "差し", "まくり", "まくり差し", "抜き", "恵まれ"]


_CACHE: dict[int, tuple[float, dict]] = {}
_CACHE_TTL = 3600  # 全期間集計なので1時間は同じ値を使う（1回約4秒のSQLを省く）。2026-12-10


def venue_kimarite_rates(conn: sqlite3.Connection, jcd: int) -> dict:
    """会場(jcd)の決まり手経験率を返す（プロセス内で1時間キャッシュ）。"""
    import time
    hit = _CACHE.get(jcd)
    if hit and time.time() - hit[0] < _CACHE_TTL:
        return hit[1]
    out = _venue_kimarite_rates(conn, jcd)
    if out.get("n_races"):
        _CACHE[jcd] = (time.time(), out)
    return out


def _venue_kimarite_rates(conn: sqlite3.Connection, jcd: int) -> dict:
    """会場(jcd)の決まり手経験率を返す。

    戻り値:
      {"jcd":..,"n_races":N,
       "venue_avg":{course:{K:rate}}, "cond":{course:{K:rate}},
       "course_win_rate":{course:rate}}   # 参考: コース別1着率(実測)
    kimarite列が無い/全NULLなら n_races=0。
    """
    try:
        rows = conn.execute(
            """SELECT COALESCE(res.entry_course, res.lane) AS course,
                      res.kimarite AS kim, COUNT(*) AS n
               FROM result res JOIN race r ON r.id = res.race_id
               WHERE r.jcd=? AND res.rank='01' AND res.kimarite IS NOT NULL
               GROUP BY course, res.kimarite""",
            (jcd,)).fetchall()
    except sqlite3.OperationalError:
        return {"jcd": jcd, "n_races": 0, "venue_avg": {}, "cond": {},
                "course_win_rate": {}}

    n_races = sum(r["n"] for r in rows)
    if n_races == 0:
        return {"jcd": jcd, "n_races": 0, "venue_avg": {}, "cond": {},
                "course_win_rate": {}}

    course_wins: dict[int, int] = {}
    cell: dict[int, dict[str, int]] = {}
    for r in rows:
        c = int(r["course"]); k = r["kim"]; n = r["n"]
        course_wins[c] = course_wins.get(c, 0) + n
        cell.setdefault(c, {})[k] = cell.setdefault(c, {}).get(k, 0) + n

    venue_avg = {c: {k: round(n / n_races, 4) for k, n in ks.items()}
                 for c, ks in cell.items()}
    cond = {c: {k: round(n / course_wins[c], 4) for k, n in ks.items()}
            for c, ks in cell.items()}
    course_win_rate = {c: round(w / n_races, 4) for c, w in course_wins.items()}
    return {"jcd": jcd, "n_races": n_races, "venue_avg": venue_avg,
            "cond": cond, "course_win_rate": course_win_rate}


def kimarite_populated(conn: sqlite3.Connection) -> bool:
    """kimarite列が存在し、1件以上値が入っているか。"""
    try:
        row = conn.execute(
            "SELECT 1 FROM result WHERE kimarite IS NOT NULL LIMIT 1").fetchone()
        return row is not None
    except sqlite3.OperationalError:
        return False
