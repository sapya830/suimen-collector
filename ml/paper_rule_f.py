"""比較用の前向き記録 F（舟券太郎特徴量入り補正モデル、購入なし）。2026-12-10 ユーザー承認。
ルールは既存 paper と同じ（3連単、60秒前オッズ<30 かつ EV>1.0、各100円仮想）。違いは 1着補正(adj) と組合せ(combo) モデルだけ。
記録先: paper_f_decisions / paper_f_bets。モデル: ml/models/paper_f/（analysis/train_paper_f.py）。pre は ml/models/paper/ を共用。"""
from __future__ import annotations
import json
from datetime import datetime, timezone
from pathlib import Path
import numpy as np, pandas as pd
from ml.features import build_features, parse_st
from ml.paper_features import RULE, COMBOS, mkt, winp, boat_features, adj_probs, combo_features, combo_init
from ml import paper_rule as base
from ml.paper_funaken import funaken_features, boat_features_f, reg_ast

MODEL_DIR = Path(__file__).resolve().parent / "models" / "paper_f"
DDL = """
CREATE TABLE IF NOT EXISTS paper_f_decisions (
  race_id INTEGER PRIMARY KEY, decided_at TEXT, board_at TEXT, status TEXT,
  n_bets INTEGER, note TEXT, model_trained_at TEXT, rule TEXT);
CREATE TABLE IF NOT EXISTS paper_f_bets (
  race_id INTEGER, combo TEXT, decided_at TEXT, board_at TEXT, odds REAL, p REAL, ev REAL,
  stake INTEGER, settled_at TEXT, hit INTEGER, payout INTEGER, PRIMARY KEY (race_id, combo));
"""
_M = None


def load_models():
    global _M
    if _M is None:
        import lightgbm as lgb
        meta = json.loads((MODEL_DIR / "meta.json").read_text(encoding="utf-8"))
        _M = dict(meta=meta, adj=lgb.Booster(model_file=str(MODEL_DIR / "adj.txt")), combo=lgb.Booster(model_file=str(MODEL_DIR / "combo.txt")))
    return _M


def ensure_tables(conn):
    conn.executescript(DDL); conn.commit()


def evaluate_race(conn, race_id: int) -> dict:
    B = base.load_models(); M = load_models()
    cu = base._close_utc(conn, race_id)
    if cu is None:
        return {"status": "skip", "note": "close_at無し", "bets": []}
    from datetime import timedelta
    ts = [x[0] for x in conn.execute("SELECT DISTINCT fetched_at FROM odds_ts WHERE race_id=? AND bet_type='3t' ORDER BY fetched_at", (race_id,))]
    def last_before(sec):
        lim = (cu - timedelta(seconds=sec)).strftime("%Y-%m-%dT%H:%M:%S")
        c = [t for t in ts if t[:19] <= lim]
        return c[-1] if c else None
    b60, b5, b15 = last_before(RULE["board_sec_before_close"]), last_before(300), last_before(900)
    if not b60:
        return {"status": "skip", "note": "締切60秒前のオッズ板なし", "bets": []}
    O60 = base._board(conn, race_id, b60)[None]; nan = np.full((1, 120), np.nan)
    O5 = base._board(conn, race_id, b5)[None] if b5 else nan
    O15 = base._board(conn, race_id, b15)[None] if b15 else nan
    O0 = base._board(conn, race_id, ts[0])[None]
    be = pd.read_sql_query("SELECT lane, exhibition, tilt, ex_course, ex_st FROM before_entry WHERE race_id=?", conn, params=(race_id,)).set_index("lane").reindex(range(1, 7))
    if be.exhibition.notna().sum() == 0:
        return {"status": "skip", "note": "直前情報なし", "board_at": b60, "bets": []}
    df = build_features(conn, stage="pre", require_result=False, race_ids=[race_id])
    if len(df) != 6:
        return {"status": "skip", "note": f"出走{len(df)}艇", "board_at": b60, "bets": []}
    df = df.sort_values("lane")
    # 2026-12-12 レビュー指摘5: 学習時の特徴量列が欠けていたら黙って NaN 埋めせず skip（理由つき）
    miss = [c for c in B["meta"]["pre"]["features"] if c not in df.columns]
    if miss:
        return {"status": "skip", "note": f"特徴量列欠落{len(miss)}: {miss[:10]}", "board_at": b60, "bets": []}
    Xp = df.reindex(columns=B["meta"]["pre"]["features"]).apply(pd.to_numeric, errors="coerce").astype(float)
    p = B["iso"].predict(B["pre"].predict(Xp)); p = (p / p.sum())[None]
    st = be.ex_st.map(lambda s: parse_st(s)[0]).to_numpy(float)[None]; sf = be.ex_st.map(lambda s: parse_st(s)[1]).to_numpy(float)[None]
    EX = be.exhibition.to_numpy(float)[None]; EC = be.ex_course.to_numpy(float)[None]
    q60, q0, q5, q15 = mkt(O60), mkt(O0), mkt(O5), mkt(O15); m60 = winp(q60)
    REG, AST = reg_ast(conn, [race_id])
    Fb = boat_features_f(boat_features(m60, winp(q0), winp(q5), winp(q15), p, EX, be.tilt.to_numpy(float)[None], EC, st, sf),
                         funaken_features(EX, EC, st, REG, AST))[M["meta"]["adj"]["features"]]
    A = adj_probs(M["adj"], m60, Fb)
    ci = np.where((O60[0] < 100) & ~np.isnan(O60[0]))[0]; ri = np.zeros_like(ci)
    Fc = combo_features(ri, ci, q60, q0, q5, q15, O60, A, m60, p, EX, st)
    pc = 1 / (1 + np.exp(-(M["combo"].predict(Fc, raw_score=True) + combo_init(q60[0, ci]))))
    ev = pc * O60[0, ci]
    sel = (O60[0, ci] < RULE["odds_cap"]) & (ev > RULE["ev_threshold"])
    bets = [{"combo": COMBOS[c], "odds": float(O60[0, c]), "p": float(pp), "ev": float(e)} for c, pp, e, s in zip(ci, pc, ev, sel) if s]
    return {"status": "ok", "board_at": b60, "bets": bets, "n_candidates": int(len(ci)), "max_ev": float(ev.max()) if len(ev) else None}


def record(conn, race_id: int) -> dict:
    ensure_tables(conn)
    if conn.execute("SELECT 1 FROM paper_f_decisions WHERE race_id=?", (race_id,)).fetchone():
        return {"status": "already"}
    try:
        r = evaluate_race(conn, race_id)
    except Exception as e:
        r = {"status": "error", "note": repr(e)[:300], "bets": []}
    now = datetime.now(timezone.utc).isoformat()
    try:
        ta = load_models()["meta"]["trained_at"]
    except Exception:
        ta = None
    conn.execute("INSERT INTO paper_f_decisions VALUES(?,?,?,?,?,?,?,?)",
                 (race_id, now, r.get("board_at"), r["status"], len(r["bets"]), r.get("note") or json.dumps({"max_ev": r.get("max_ev")}), ta, json.dumps(RULE)))
    for b in r["bets"]:
        conn.execute("INSERT OR IGNORE INTO paper_f_bets(race_id,combo,decided_at,board_at,odds,p,ev,stake) VALUES(?,?,?,?,?,?,?,?)",
                     (race_id, b["combo"], now, r["board_at"], b["odds"], b["p"], b["ev"], RULE["stake_yen"]))
    conn.commit()
    return r


def settle(conn) -> int:
    ensure_tables(conn)
    rows = conn.execute("""SELECT b.race_id, b.combo, p.combo, p.amount FROM paper_f_bets b
                           JOIN payout p ON p.race_id=b.race_id AND p.bet_type='3t' WHERE b.settled_at IS NULL""").fetchall()
    now = datetime.now(timezone.utc).isoformat()
    for rid, combo, wc, amt in rows:
        hit = int(wc == combo)
        conn.execute("UPDATE paper_f_bets SET settled_at=?, hit=?, payout=? WHERE race_id=? AND combo=?", (now, hit, int(amt) if hit and amt else 0, rid, combo))
    conn.commit()
    return len(rows)


def summary(conn) -> dict:
    ensure_tables(conn)
    r = conn.execute("SELECT count(*), sum(stake), sum(payout), sum(hit), count(distinct race_id) FROM paper_f_bets WHERE settled_at IS NOT NULL").fetchone()
    d = conn.execute("SELECT status, count(*) FROM paper_f_decisions GROUP BY status").fetchall()
    return {"settled_bets": r[0], "stake": r[1] or 0, "payout": r[2] or 0, "hits": r[3] or 0, "races": r[4],
            "roi": (r[2] or 0) / r[1] if r[1] else None, "decisions": dict(d)}
