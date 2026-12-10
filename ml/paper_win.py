"""単勝の候補ルールの前向き記録（購入なし）。2026-12-09 追加。
背景: reports/resid_crosspool_2026-12-09.md。確定オッズ上では回収率1.2前後だが、締切前オッズでの再現は未確認。
ルール（判断時点の最新オッズで判定、各100円仮想）:
  L1W3 : 1号艇の単勝オッズ >= 3.0
  XPOOL: 3連単オッズから逆算した1着確率 × 単勝オッズ >= 1.0（5・6号艇で単勝10倍以上は除外）
精算: 結果の着順と、締切後に取得した確定単勝オッズ(=払戻/100)で計算。欠場・F・Lは返還（payout=stake, hit=-1）。"""
from __future__ import annotations
import json
from datetime import datetime, timedelta, timezone

RULES = {"L1W3": {"lane": 1, "min_odds": 3.0},
         "XPOOL": {"ev_threshold": 1.0, "exclude_lanes_odds_ge": {"lanes": [5, 6], "odds": 10.0}}}
STAKE = 100
DDL = """
CREATE TABLE IF NOT EXISTS paper_win_decisions (
  race_id INTEGER PRIMARY KEY, decided_at TEXT, win_board_at TEXT, t3_board_at TEXT,
  status TEXT, note TEXT, rules TEXT);
CREATE TABLE IF NOT EXISTS paper_win_bets (
  race_id INTEGER, rule TEXT, lane INTEGER, decided_at TEXT, win_board_at TEXT,
  odds REAL, p3 REAL, ev REAL, stake INTEGER,
  settled_at TEXT, hit INTEGER, final_odds REAL, payout INTEGER,
  PRIMARY KEY (race_id, rule, lane));
"""


def ensure_tables(conn):
    conn.executescript(DDL); conn.commit()


def _close_utc(conn, race_id):
    r = conn.execute("SELECT race_date, close_at FROM race WHERE id=?", (race_id,)).fetchone()
    if not r or not r[1]:
        return None
    return datetime.strptime(f"{r[0]} {r[1]}", "%Y-%m-%d %H:%M") - timedelta(hours=9)


def _latest_board(conn, race_id, bet_type, until_iso=None):
    q = "SELECT max(fetched_at) FROM odds_ts WHERE race_id=? AND bet_type=?"
    args = [race_id, bet_type]
    if until_iso:
        q += " AND substr(fetched_at,1,19)<=?"; args.append(until_iso)
    t = conn.execute(q, args).fetchone()[0]
    if not t:
        return None, {}
    rows = conn.execute("SELECT combo, odds FROM odds_ts WHERE race_id=? AND bet_type=? AND fetched_at=?",
                        (race_id, bet_type, t)).fetchall()
    return t, {c: v for c, v in rows if v}


def evaluate_race(conn, race_id: int) -> dict:
    cu = _close_utc(conn, race_id)
    if cu is None:
        return {"status": "skip", "note": "close_at無し", "bets": []}
    lim = cu.strftime("%Y-%m-%dT%H:%M:%S")  # 締切前のスナップショットだけ使う
    tw, win = _latest_board(conn, race_id, "win", lim)
    t3, b3 = _latest_board(conn, race_id, "3t", lim)
    if not win or len(win) < 6:
        return {"status": "skip", "note": "締切前の単勝オッズなし", "win_board_at": tw, "t3_board_at": t3, "bets": []}
    ow = {int(k): float(v) for k, v in win.items() if str(k).isdigit()}
    bets = []
    r1 = RULES["L1W3"]
    if ow.get(1, 0) >= r1["min_odds"]:
        bets.append({"rule": "L1W3", "lane": 1, "odds": ow[1], "p3": None, "ev": None})
    note = {}
    if b3 and len(b3) >= 100:
        inv = {c: 1.0 / v for c, v in b3.items() if v and v > 0}
        s = sum(inv.values())
        p1 = {l: 0.0 for l in range(1, 7)}
        for c, x in inv.items():
            try:
                p1[int(c.split("-")[0])] += x / s
            except Exception:
                pass
        ex = RULES["XPOOL"]["exclude_lanes_odds_ge"]
        for l in range(1, 7):
            o = ow.get(l)
            if not o:
                continue
            ev = p1[l] * o
            if l in ex["lanes"] and o >= ex["odds"]:
                continue
            if ev >= RULES["XPOOL"]["ev_threshold"]:
                bets.append({"rule": "XPOOL", "lane": l, "odds": o, "p3": p1[l], "ev": ev})
        note["p1"] = {l: round(v, 4) for l, v in p1.items()}
    else:
        note["xpool"] = "締切前の3連単オッズなし"
    return {"status": "ok", "win_board_at": tw, "t3_board_at": t3, "bets": bets, "note": json.dumps(note, ensure_ascii=False)}


def record(conn, race_id: int) -> dict:
    ensure_tables(conn)
    if conn.execute("SELECT 1 FROM paper_win_decisions WHERE race_id=?", (race_id,)).fetchone():
        return {"status": "already", "bets": []}
    try:
        r = evaluate_race(conn, race_id)
    except Exception as e:
        r = {"status": "error", "note": repr(e)[:300], "bets": []}
    now = datetime.now(timezone.utc).isoformat()
    conn.execute("INSERT INTO paper_win_decisions VALUES(?,?,?,?,?,?,?)",
                 (race_id, now, r.get("win_board_at"), r.get("t3_board_at"), r["status"], r.get("note"), json.dumps(RULES)))
    for b in r["bets"]:
        conn.execute("""INSERT OR IGNORE INTO paper_win_bets(race_id,rule,lane,decided_at,win_board_at,odds,p3,ev,stake)
                        VALUES(?,?,?,?,?,?,?,?,?)""",
                     (race_id, b["rule"], b["lane"], now, r.get("win_board_at"), b["odds"], b["p3"], b["ev"], STAKE))
    conn.commit()
    return r


def settle(conn) -> int:
    ensure_tables(conn)
    pend = conn.execute("SELECT DISTINCT race_id FROM paper_win_bets WHERE settled_at IS NULL").fetchall()
    n = 0
    now = datetime.now(timezone.utc).isoformat()
    for (rid,) in pend:
        res = {l: str(rk).strip() for l, rk in conn.execute("SELECT lane, rank FROM result WHERE race_id=?", (rid,))}
        if not res:
            continue
        cu = _close_utc(conn, rid)
        tf, fin = _latest_board(conn, rid, "win")
        if not tf or tf[:19] <= cu.strftime("%Y-%m-%dT%H:%M:%S"):
            continue  # 確定オッズ未取得
        fo = {int(k): float(v) for k, v in fin.items() if str(k).isdigit()}
        for rule, lane, stake in conn.execute("SELECT rule, lane, stake FROM paper_win_bets WHERE race_id=? AND settled_at IS NULL", (rid,)).fetchall():
            rk = res.get(lane)
            if rk is None or rk in ("F", "L", "K", "K0", "K1", "L0", "L1"):
                hit, pay = -1, stake  # 返還
            else:
                hit = int(rk in ("01", "1"))
                pay = int(round(fo.get(lane, 0) * 100)) * stake // 100 if hit else 0
            conn.execute("UPDATE paper_win_bets SET settled_at=?, hit=?, final_odds=?, payout=? WHERE race_id=? AND rule=? AND lane=?",
                         (now, hit, fo.get(lane), pay, rid, rule, lane))
            n += 1
    conn.commit()
    return n


def summary(conn) -> dict:
    ensure_tables(conn)
    out = {}
    for rule, nb, st, pay, hits, nr, oddsdec, oddsfin in conn.execute(
            """SELECT rule, count(*), sum(stake), sum(payout), sum(hit=1), count(distinct race_id), avg(odds), avg(final_odds)
               FROM paper_win_bets WHERE settled_at IS NOT NULL GROUP BY rule"""):
        out[rule] = {"bets": nb, "stake": st, "payout": pay, "hits": hits, "races": nr,
                     "roi": pay / st if st else None, "avg_odds_decision": oddsdec, "avg_odds_final": oddsfin}
    out["decisions"] = dict(conn.execute("SELECT status, count(*) FROM paper_win_decisions GROUP BY status").fetchall())
    return out
