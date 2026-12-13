"""TMQ-150：2連複 cross-pool ルールの前向き記録（購入なし、各100円仮想）。2026-12-12 追加。
仕様: 事前登録「TMQ-150」（2026-12-12 08:44 JST 封印、reports/prereg_tmq150_2026-12-12.md）。閾値・条件は変えない。

ルール（文書どおり）
- 3連単板 O^T: 締切60秒前以前の最後の1枚（paper と同じ）。2連複板 O^Q: 締切4.5〜2.5分前（270〜150秒前）に取得した板（窓内に複数あれば最後の1枚）。
- ペア採用: 両板の実取得時刻の差が150秒以内。
- r_+ = 1/O^T, r_- = 1/(O^T+0.1)。E_ab = 1・2着が {a,b} の3連単8点。
  p_-(ab) = Σ_E r_- / (Σ_E r_- + Σ_{E以外} r_+)。Harville は使わない。
- 採用: p_-(ab) × (O^Q_ab − 0.1) ≥ 1.08 の組をすべて記録（各100円）。
- 除外: 出走6艇・3連単120点・2連複15点のどれかが欠ける / 時刻差150秒超 / O^Q<3.0 / O^Q>25.0 /
  E_ab の1点の 1/O^T が8点の 1/O^T の和の1/2超 / 市場整合 Σ1/(O^T+0.1) < 4/3 ≤ Σ1/O^T を満たさない。
- 精算: 公式の確定払戻（payout の 2f）。組に返還欠場（F・L・K・欠）の艇を含む、または2連複不成立は返還。

表示仕様の注記（2026-12-12 実測、saku 承認「A」）
- 3連単は1000倍以上が整数表示（1倍単位の切り捨て。例 払戻102,190円→表示1021）。文書の前提（0.1刻み）は1000倍以上で成り立たない。
  文書どおり r_- は全セル +0.1 で計算する。1000倍以上を +1.0 にした場合との差は、12/9〜11 の締切60秒前板309レースで
  p_- の相対差 最大0.070%、市場整合チェックの合否は 309/309 で同じ。1000倍未満と2連複はすべて0.1刻み（払戻÷100と一致）。
"""
from __future__ import annotations
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone

RULE = {"name": "TMQ-150", "sealed_at": "2026-12-12T08:44+09:00",
        "t3_sec_before_close": 60, "q_window_sec_before_close": [150, 270], "max_pair_gap_sec": 150,
        "tick": 0.1, "threshold": 1.08, "q_odds_min": 3.0, "q_odds_max": 25.0,
        "max_cell_share": 0.5, "market_sum": 4 / 3, "stake_yen": 100}
STAKE = RULE["stake_yen"]
REFUND_RANKS = {"F", "L", "L0", "L1", "K", "K0", "K1", "欠"}   # 返還欠場（フライング・出遅れ・欠場）
DDL = """
CREATE TABLE IF NOT EXISTS paper_tmq_decisions (
  race_id INTEGER PRIMARY KEY, decided_at TEXT, t3_board_at TEXT, q_board_at TEXT, gap_sec REAL,
  status TEXT, note TEXT, rule TEXT);
CREATE TABLE IF NOT EXISTS paper_tmq_bets (
  race_id INTEGER, combo TEXT, decided_at TEXT, t3_board_at TEXT, q_board_at TEXT,
  q_odds REAL, p_minus REAL, edge REAL, stake INTEGER,
  settled_at TEXT, hit INTEGER, payout INTEGER,
  PRIMARY KEY (race_id, combo));
"""


def ensure_tables(conn):
    conn.executescript(DDL); conn.commit()


def _ts(s: str) -> datetime:
    t = datetime.fromisoformat(s)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _close_utc(conn, race_id):
    r = conn.execute("SELECT race_date, close_at FROM race WHERE id=?", (race_id,)).fetchone()
    if not r or not r[1]:
        return None
    return (datetime.strptime(f"{r[0]} {r[1]}", "%Y-%m-%d %H:%M") - timedelta(hours=9)).replace(tzinfo=timezone.utc)


def _board(conn, race_id, bet_type, t):
    return {c: v for c, v in conn.execute(
        "SELECT combo, odds FROM odds_ts WHERE race_id=? AND bet_type=? AND fetched_at=?", (race_id, bet_type, t))}


def _times(conn, race_id, bet_type):
    return [x[0] for x in conn.execute(
        "SELECT DISTINCT fetched_at FROM odds_ts WHERE race_id=? AND bet_type=?", (race_id, bet_type))]


def _pair_key(combo: str) -> str:
    a, b = combo.split("-")[:2]
    return "-".join(sorted((a, b), key=int))


def _complete(board: dict, n: int) -> bool:
    return len(board) == n and all(v is not None and float(v) > 0 for v in board.values())


def evaluate_race(conn, race_id: int) -> dict:
    out = {"bets": []}
    cu = _close_utc(conn, race_id)
    if cu is None:
        return {**out, "status": "skip", "note": "close_at無し"}
    n_boat = conn.execute("SELECT count(*) FROM program_entry WHERE race_id=?", (race_id,)).fetchone()[0]
    if n_boat != 6:
        return {**out, "status": "skip", "note": f"出走{n_boat}艇"}
    t3s = [t for t in _times(conn, race_id, "3t") if (cu - _ts(t)).total_seconds() >= RULE["t3_sec_before_close"]]
    if not t3s:
        return {**out, "status": "skip", "note": "締切60秒前の3連単板なし"}
    t3 = max(t3s, key=_ts)
    lo, hi = RULE["q_window_sec_before_close"]
    tqs = [t for t in _times(conn, race_id, "2f") if lo <= (cu - _ts(t)).total_seconds() <= hi]
    out.update(t3_board_at=t3)
    if not tqs:
        return {**out, "status": "skip", "note": "締切4.5〜2.5分前の2連複板なし"}
    tq = max(tqs, key=_ts)
    gap = abs((_ts(t3) - _ts(tq)).total_seconds())
    out.update(q_board_at=tq, gap_sec=gap)
    if gap > RULE["max_pair_gap_sec"]:
        return {**out, "status": "skip", "note": f"取得時刻差{gap:.0f}秒>150"}
    OT, OQ = _board(conn, race_id, "3t", t3), _board(conn, race_id, "2f", tq)
    if not _complete(OT, 120):
        return {**out, "status": "skip", "note": f"3連単{sum(1 for v in OT.values() if v and v > 0)}点"}
    if not _complete(OQ, 15):
        return {**out, "status": "skip", "note": f"2連複{sum(1 for v in OQ.values() if v and v > 0)}点"}
    OT = {k: float(v) for k, v in OT.items()}
    tick = RULE["tick"]
    rp = {k: 1.0 / o for k, o in OT.items()}
    rm = {k: 1.0 / (o + tick) for k, o in OT.items()}
    s_p, s_m = sum(rp.values()), sum(rm.values())
    if not (s_m < RULE["market_sum"] <= s_p):
        return {**out, "status": "skip", "note": f"市場整合NG Σ1/(O+0.1)={s_m:.5f} Σ1/O={s_p:.5f}"}
    E = defaultdict(list)
    for k in OT:
        E[_pair_key(k)].append(k)
    if len(E) != 15 or any(len(v) != 8 for v in E.values()):
        return {**out, "status": "skip", "note": "3連単の組合せ不整合"}
    cand = {}
    for kq, oq in OQ.items():
        ab = _pair_key(kq); oq = float(oq)
        if oq < RULE["q_odds_min"] or oq > RULE["q_odds_max"]:
            continue
        ks = E[ab]
        ep = sum(rp[k] for k in ks)
        if max(rp[k] for k in ks) > RULE["max_cell_share"] * ep:
            continue
        em = sum(rm[k] for k in ks)
        pm = em / (em + (s_p - ep))
        val = pm * (oq - tick)
        cand[ab] = round(val, 4)
        if val >= RULE["threshold"]:
            out["bets"].append({"combo": ab, "q_odds": oq, "p_minus": pm, "edge": val - 1})
    note = {"sum_rp": round(s_p, 5), "sum_rm": round(s_m, 5), "n_eligible": len(cand),
            "max_val": max(cand.values()) if cand else None}
    return {**out, "status": "ok", "note": json.dumps(note, ensure_ascii=False)}


def record(conn, race_id: int) -> dict:
    ensure_tables(conn)
    if conn.execute("SELECT 1 FROM paper_tmq_decisions WHERE race_id=?", (race_id,)).fetchone():
        return {"status": "already", "bets": []}
    try:
        r = evaluate_race(conn, race_id)
    except Exception as e:
        r = {"status": "error", "note": repr(e)[:300], "bets": []}
    now = datetime.now(timezone.utc).isoformat()
    conn.execute("INSERT INTO paper_tmq_decisions VALUES(?,?,?,?,?,?,?,?)",
                 (race_id, now, r.get("t3_board_at"), r.get("q_board_at"), r.get("gap_sec"),
                  r["status"], r.get("note"), json.dumps(RULE, ensure_ascii=False)))
    for b in r["bets"]:
        conn.execute("""INSERT OR IGNORE INTO paper_tmq_bets(race_id,combo,decided_at,t3_board_at,q_board_at,q_odds,p_minus,edge,stake)
                        VALUES(?,?,?,?,?,?,?,?,?)""",
                     (race_id, b["combo"], now, r.get("t3_board_at"), r.get("q_board_at"), b["q_odds"], b["p_minus"], b["edge"], STAKE))
    conn.commit()
    return r


def settle(conn) -> int:
    """公式の確定払戻・返還で精算。payout(2f) と result の両方がそろったレースだけ。"""
    ensure_tables(conn)
    n = 0
    now = datetime.now(timezone.utc).isoformat()
    for (rid,) in conn.execute("SELECT DISTINCT race_id FROM paper_tmq_bets WHERE settled_at IS NULL").fetchall():
        pay = conn.execute("SELECT combo, amount FROM payout WHERE race_id=? AND bet_type='2f'", (rid,)).fetchone()
        res = {l: str(rk).strip() for l, rk in conn.execute("SELECT lane, rank FROM result WHERE race_id=?", (rid,))}
        if not pay or not res:
            continue
        wc = _pair_key(pay[0]) if pay[0] else None
        for combo, stake in conn.execute("SELECT combo, stake FROM paper_tmq_bets WHERE race_id=? AND settled_at IS NULL", (rid,)).fetchall():
            lanes = [int(x) for x in combo.split("-")]
            if wc is None or any(res.get(l) in REFUND_RANKS or res.get(l) is None for l in lanes):
                hit, p = -1, stake          # 返還（不成立・返還欠場）
            elif combo == wc:
                hit, p = 1, int(pay[1]) * stake // 100
            else:
                hit, p = 0, 0
            conn.execute("UPDATE paper_tmq_bets SET settled_at=?, hit=?, payout=? WHERE race_id=? AND combo=?",
                         (now, hit, p, rid, combo))
            n += 1
    conn.commit()
    return n


def summary(conn) -> dict:
    """件数の報告だけ（判定は5,000点到達時に1回。途中で回収率の判定はしない）。"""
    ensure_tables(conn)
    r = conn.execute("""SELECT count(*), sum(settled_at IS NOT NULL), sum(hit=-1), count(distinct race_id)
                        FROM paper_tmq_bets""").fetchone()
    d = dict(conn.execute("SELECT status, count(*) FROM paper_tmq_decisions GROUP BY status").fetchall())
    return {"bets": r[0], "settled": r[1] or 0, "refunded": r[2] or 0, "races_with_bet": r[3],
            "target_bets": 5000, "decisions": d}
