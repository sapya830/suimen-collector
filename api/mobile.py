"""スマホ用画面(/m)向けの軽量API。2026-12-10 追加。表示専用で購入処理は持たない。

GET /m                  スマホ画面(frontend/m.html)
GET /m/board?date=      締切順のレース一覧＋paper/paper_f/paper_win の判断・精算
GET /m/signals?ids=     指定レースの注目信号(ml.alerts.compute_signals)。1分キャッシュ
GET /m/race/{race_id}   出走表＋AI確率＋3連単候補(確率順・最新オッズ・EV)＋paper判断
GET /m/paper_win?days=  単勝paper記録の集計と明細
GET /m/manshu?dim=&period=&date=  万舟率(3連単1万円以上)の集計。data/manshu.db を読むだけ
GET /m/manshu_ai?date=|race_id=   AI万舟率(ml/models_manshu、表示専用)
GET /m/hitrate?date=    各レースのAI上位N点の推定的中率（ml/hitrate、較正済み、表示専用）。2026-12-11
GET /m/ai_record        AIの◎・本線3連単の前向き成績（forecast、2026-12-10 の現行モデル以降）。2026-12-14
"""
from __future__ import annotations

import logging
import sqlite3
import time
from datetime import date as _date, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from api.common import board_meta, connect  # busy_timeout 付き接続（2026-12-13）

log = logging.getLogger("uvicorn.error")

router = APIRouter()
M_HTML = Path(__file__).resolve().parent.parent / "frontend" / "m.html"
_NO_CACHE = {"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"}
_SIG_CACHE: dict[int, tuple[float, dict | None]] = {}


def _warmup():
    """起動直後に裏で lightgbm/モデル読込と当日開催場の決まり手集計を済ませ、
    スマホで最初にレースを開いたときの待ち(約20秒)をなくす。失敗しても無視。"""
    try:
        from ml.predict import predict_race
        from ml.kimarite import venue_kimarite_rates
        conn = connect()
        try:
            today = _date.today().isoformat()
            rows = conn.execute("SELECT MIN(id) AS id, jcd FROM race WHERE race_date=? GROUP BY jcd",
                                (today,)).fetchall()
            for r in rows:
                venue_kimarite_rates(conn, r["jcd"])
            if rows:
                for st in ("pre", "post"):
                    try:
                        predict_race(conn, rows[0]["id"], stage=st)
                    except Exception:
                        pass
            # 2026-12-10: PC版の出走表(/races/{id}/suimen)も場ごとの初回集計(節間展示順位・潮汐)を先に済ませる
            try:
                import time as _t
                _t.sleep(2)
                from api.server import race_for_suimen
                for r in conn.execute("SELECT MAX(id) AS id FROM race WHERE race_date=? GROUP BY jcd", (today,)).fetchall():
                    try:
                        race_for_suimen(r["id"])
                    except Exception:
                        pass
            except Exception:
                pass
        finally:
            conn.close()
    except Exception:
        pass


import threading as _threading  # noqa: E402
_threading.Thread(target=_warmup, name="mobile-warmup", daemon=True).start()


def _q(conn, sql, params=()):
    """テーブル未作成（paper_f 等）だけは「データなし」として空を返す。
    それ以外の DB エラー（ロック・破損など）はログに残して 500 にする。2026-12-13: 以前はすべて握りつぶしていた。"""
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return []
        log.error("DB error in /m: %s | %s", e, " ".join(sql.split())[:160])
        raise HTTPException(500, f"DBエラー: {e}")


@router.get("/m", include_in_schema=False)
def mobile_page():
    if not M_HTML.exists():
        raise HTTPException(404, "frontend/m.html がありません")
    return FileResponse(str(M_HTML), media_type="text/html; charset=utf-8", headers=_NO_CACHE)


@router.get("/pc", include_in_schema=False)
def pc_page():
    """2026-12-10 試作: PC用の1レース1画面（データは /m と同じ API）。"""
    p = M_HTML.parent / "pc.html"
    if not p.exists():
        raise HTTPException(404, "frontend/pc.html がありません")
    return FileResponse(str(p), media_type="text/html; charset=utf-8", headers=_NO_CACHE)


@router.get("/m/board")
def board(date: str | None = None):
    d = date or _date.today().isoformat()
    conn = connect()
    try:
        races = _q(conn, """SELECT r.id, r.jcd, v.name AS venue, r.race_no, r.close_at, r.grade_class
                            FROM race r JOIN venue v ON v.jcd=r.jcd
                            WHERE r.race_date=? ORDER BY r.close_at, r.jcd""", (d,))
        ids = [r["id"] for r in races]
        if not ids:
            return {"date": d, "races": []}
        ph = ",".join("?" * len(ids))
        res3 = {r["race_id"]: r for r in _q(conn, f"SELECT race_id, combo, amount FROM payout WHERE bet_type='3t' AND race_id IN ({ph})", ids)}
        win1 = {}
        for r in _q(conn, f"SELECT race_id, lane FROM result WHERE rank IN ('01','1') AND race_id IN ({ph})", ids):
            win1[r["race_id"]] = r["lane"]
        ex = {r["race_id"] for r in _q(conn, f"SELECT DISTINCT race_id FROM before_entry WHERE exhibition IS NOT NULL AND race_id IN ({ph})", ids)}
        cc: dict[int, list] = {}  # 展示で枠番と違うコースに入った艇 [[枠, コース], ...]
        for r in _q(conn, f"SELECT race_id, lane, ex_course FROM before_entry WHERE ex_course IS NOT NULL AND ex_course<>lane AND race_id IN ({ph}) ORDER BY race_id, ex_course", ids):
            cc.setdefault(r["race_id"], []).append([r["lane"], r["ex_course"]])
        fc = {r["race_id"]: r for r in _q(conn, f"SELECT race_id, top1_lane, top1_prob, top_combo FROM forecast WHERE race_id IN ({ph})", ids)}

        def bets(table, cols):
            out: dict[int, list] = {}
            for r in _q(conn, f"SELECT race_id, {cols} FROM {table} WHERE race_id IN ({ph})", ids):
                out.setdefault(r.pop("race_id"), []).append(r)
            return out
        pb = bets("paper_bets", "combo, odds, ev, hit, payout")
        pfb = bets("paper_f_bets", "combo, odds, ev, hit, payout")
        pwb = bets("paper_win_bets", "rule, lane, odds, ev, hit, final_odds, payout")
        pd = {r["race_id"]: r["status"] for r in _q(conn, f"SELECT race_id, status FROM paper_decisions WHERE race_id IN ({ph})", ids)}
        for r in races:
            i = r["id"]
            p3 = res3.get(i)
            r["result_3t"] = p3["combo"] if p3 else None
            r["payout_3t"] = p3["amount"] if p3 else None
            r["winner"] = win1.get(i)
            r["has_exhibition"] = i in ex
            r["course_change"] = cc.get(i, [])
            r["forecast"] = fc.get(i)
            r["paper"] = pb.get(i, [])
            r["paper_f"] = pfb.get(i, [])
            r["paper_win"] = pwb.get(i, [])
            r["paper_status"] = pd.get(i)
        return {"date": d, "now": datetime.now().strftime("%H:%M:%S"), "races": races}
    finally:
        conn.close()


def _signals(conn, rid: int):
    hit = _SIG_CACHE.get(rid)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    try:
        from ml.alerts import compute_signals
        s = compute_signals(conn, rid, stage="post" if conn.execute(
            "SELECT 1 FROM before_entry WHERE race_id=? AND exhibition IS NOT NULL", (rid,)).fetchone() else "pre")
    except Exception as e:  # モデル未整備など
        s = {"race_id": rid, "error": str(e), "signals": []}
    _SIG_CACHE[rid] = (time.time(), s)
    return s


@router.get("/m/signals")
def signals(ids: str = Query(..., description="race_id をカンマ区切り(最大24)")):
    rids = [int(x) for x in ids.split(",") if x.strip().isdigit()][:24]
    conn = connect()
    try:
        return {str(r): _signals(conn, r) for r in rids}
    finally:
        conn.close()


@router.get("/m/race/{race_id}")
def race(race_id: int, top: int = Query(20, ge=1, le=120)):
    import numpy as np
    from ml.ev import latest_odds_board
    from ml.trifecta import trifecta_probs
    conn = connect()
    try:
        head = _q(conn, """SELECT r.id, r.race_date, r.jcd, v.name AS venue, r.race_no, r.close_at, r.grade_class
                           FROM race r JOIN venue v ON v.jcd=r.jcd WHERE r.id=?""", (race_id,))
        if not head:
            raise HTTPException(404, "race not found")
        prog = _q(conn, """SELECT pe.lane, pe.reg_no, pe.name, pe.grade, pe.nat_win, pe.loc_win, pe.motor_top2,
                                  pe.nat_top2, pe.loc_top2,
                                  CASE WHEN pe.boat_no IS NULL OR pe.boat_top2 > 100 THEN NULL ELSE pe.boat_top2 END AS boat_top2,  -- 芦屋・福岡は出走表の列ずれでボート番号が取れず値が壊れる（2026-12-14 レビュー）
                                  be.exhibition, be.ex_st, be.ex_course
                           FROM program_entry pe LEFT JOIN before_entry be
                             ON be.race_id=pe.race_id AND be.lane=pe.lane
                           WHERE pe.race_id=? ORDER BY pe.lane""", (race_id,))
        if not prog:  # before_entry に st 列が無い場合の保険
            prog = _q(conn, """SELECT lane, name, grade, nat_win, loc_win, motor_top2 FROM program_entry
                               WHERE race_id=? ORDER BY lane""", (race_id,))
        stage = "post" if any(p.get("exhibition") for p in prog) else "pre"
        # 2026-12-13: 締切前で5分超前の板・点数が欠けた板では EV を出さない（画面で色付けしない）
        meta3 = board_meta(conn, race_id, "3t", head[0]["race_date"], head[0]["close_at"])
        ai, cands, err = None, [], None
        try:
            from ml.predict import predict_race
            ai = predict_race(conn, race_id, stage=stage)
            boats = (ai or {}).get("boats") or []
            try:  # 2026-12-14 2連対・3連対の補正後確率（表示専用）
                from ml.hitrate import place_calibrate
                for kind in ("top2", "top3"):
                    v = place_calibrate([b[f"{kind}_prob"] for b in boats], stage, kind)
                    if v is not None:
                        for b, x in zip(boats, v):
                            b[f"{kind}_cal"] = round(float(x), 4)
            except Exception:
                pass
            if len(boats) == 6:
                p = np.array([b["win_prob"] for b in sorted(boats, key=lambda b: b["lane"])])
                combos, tri = trifecta_probs(p)
                odds = latest_odds_board(conn, race_id)
                order = np.argsort(-tri)[:max(1, min(top, 120))]
                try:  # 2026-12-11 推定的中率（較正済み、表示専用）
                    from ml.hitrate import calibrate
                    cal = calibrate(tri, stage)
                except Exception:
                    cal = None
                for k in order:
                    c = combos[k]
                    o = odds.get(c)
                    cands.append({"combo": c, "prob": round(float(tri[k]), 4), "odds": o,
                                  "p_cal": round(float(cal[k]), 4) if cal is not None else None,
                                  "ev": round(float(tri[k]) * o, 3) if (o and meta3["usable"]) else None})
        except Exception as e:
            err = str(e)
        tenkai = _tenkai(conn, head[0]["jcd"], prog, ai)
        odds3 = latest_odds_board(conn, race_id)
        win = latest_odds_board(conn, race_id, "win")
        board_at = conn.execute("SELECT MAX(fetched_at) FROM odds_ts WHERE race_id=? AND bet_type='3t'", (race_id,)).fetchone()[0]
        return {
            "race": head[0], "stage": stage, "entries": prog,
            "ai": ai, "ai_error": err, "candidates": cands, "tenkai": tenkai,
            "odds_3t": odds3, "odds_win": win, "odds_at": board_at, "odds_meta": meta3,
            "signals": _signals(conn, race_id),
            "result": _q(conn, "SELECT lane, rank FROM result WHERE race_id=? ORDER BY rank", (race_id,)),
            "payout": _q(conn, "SELECT bet_type, combo, amount FROM payout WHERE race_id=?", (race_id,)),
            "paper": _q(conn, "SELECT combo, odds, ev, hit, payout FROM paper_bets WHERE race_id=?", (race_id,)),
            "paper_f": _q(conn, "SELECT combo, odds, ev, hit, payout FROM paper_f_bets WHERE race_id=?", (race_id,)),
            "paper_win": _q(conn, "SELECT rule, lane, odds, ev, hit, final_odds, payout FROM paper_win_bets WHERE race_id=?", (race_id,)),
        }
    finally:
        conn.close()


def _tenkai(conn, jcd: int, prog: list, ai: dict | None) -> dict | None:
    """2026-12-14 UI第3段階: 決まり手（展開）の目安。表示専用。
    今レース(K) = Σ_艇 AI1着確率 × この場で「その艇の進入コースが勝ったとき決まり手がKだった割合」（ml/kimarite）。
    場平均(K) = この場の全レースで決まり手がKだった割合。結果の kimarite が取込済みのレースだけで数える。"""
    try:
        boats = {b["lane"]: b["win_prob"] for b in ((ai or {}).get("boats") or [])}
        if len(boats) != 6:
            return None
        from ml.kimarite import KIMARITE_ORDER, venue_kimarite_rates
        k = venue_kimarite_rates(conn, jcd)
        if not k.get("n_races"):
            return None
        cond, vavg = k["cond"], k["venue_avg"]
        race_k: dict[str, float] = {}
        per_boat = []
        for e in prog:
            c = e.get("ex_course") or e["lane"]
            p = boats.get(e["lane"], 0.0)
            ks = cond.get(c) or cond.get(str(c)) or {}
            row = {"lane": e["lane"], "course": c, "win_prob": p,
                   "kim": {kk: round(p * v, 4) for kk, v in ks.items()}}
            per_boat.append(row)
            for kk, v in ks.items():
                race_k[kk] = race_k.get(kk, 0.0) + p * v
        venue_k: dict[str, float] = {}
        for ks in vavg.values():
            for kk, v in ks.items():
                venue_k[kk] = venue_k.get(kk, 0.0) + v
        order = [x for x in KIMARITE_ORDER if x in race_k or x in venue_k]
        return {"n_races": k["n_races"], "order": order,
                "race": {x: round(race_k.get(x, 0.0), 4) for x in order},
                "venue": {x: round(venue_k.get(x, 0.0), 4) for x in order},
                "boats": per_boat}
    except Exception as e:  # noqa: BLE001  表示の補助なので失敗しても本体は返す
        log.warning("tenkai failed: %s", e)
        return None


ROI_MIN_BETS = 300

# 2026-12-14 UI第3段階: AI予想の前向き記録（forecast。run_alerts が締切30分前以内・結果が出る前に保存）
# 現行の表示モデル（pre）に差し替えた 2026-12-10 11:42 JST より後に保存した予想だけを数える。
AI_RECORD_SINCE = "2026-12-10T02:42:00"


@router.get("/m/ai_record")
def ai_record():
    """AIの◎（1着確率1位）と本線3連単の前向き成績。読むだけ（突合は結果表から都度計算、forecast は更新しない）。
    表示規律: 300レース未満は回収率を返さない。日別の回収率は出さない。"""
    conn = connect()
    try:
        rows = _q(conn, """SELECT f.race_id, f.top1_lane, f.top1_prob, f.top_combo, f.top_combo_prob,
                                  (SELECT CAST(res.rank AS INTEGER) FROM result res
                                    WHERE res.race_id=f.race_id AND res.lane=f.top1_lane) AS top1_rank,
                                  (SELECT p.combo FROM payout p WHERE p.race_id=f.race_id AND p.bet_type='3t' LIMIT 1) AS win_combo,
                                  (SELECT p.amount FROM payout p WHERE p.race_id=f.race_id AND p.bet_type='3t' LIMIT 1) AS amount
                           FROM forecast f
                           WHERE f.stage='pre' AND f.made_at >= ?""", (AI_RECORD_SINCE,))
        done = [r for r in rows if r["win_combo"]]
        n = len(done)
        out = {"since": "2026-12-10", "stage": "pre", "n": n, "pending": len(rows) - n,
               "roi_min_bets": ROI_MIN_BETS}
        if not n:
            return out
        ok = [r for r in done if r["top1_rank"] is not None]
        out["honmei"] = {
            "n": len(ok),
            "pred_win": round(sum(r["top1_prob"] for r in ok) / len(ok), 4) if ok else None,
            "win": round(sum(1 for r in ok if r["top1_rank"] == 1) / len(ok), 4) if ok else None,
            "top2": round(sum(1 for r in ok if 1 <= r["top1_rank"] <= 2) / len(ok), 4) if ok else None,
            "top3": round(sum(1 for r in ok if 1 <= r["top1_rank"] <= 3) / len(ok), 4) if ok else None,
        }
        hits = [r for r in done if r["top_combo"] == r["win_combo"]]
        line = {"n": n, "hit": round(len(hits) / n, 4),
                "pred_hit": round(sum(r["top_combo_prob"] or 0 for r in done) / n, 4)}
        try:  # 本線1点の推定的中率（補正後）の平均
            from ml.hitrate import calibrate
            line["pred_hit_cal"] = round(float(calibrate([r["top_combo_prob"] or 0 for r in done], "pre").mean()), 4)
        except Exception:
            pass
        if n >= ROI_MIN_BETS:
            import numpy as np
            ret = np.array([(r["amount"] or 0) if r["top_combo"] == r["win_combo"] else 0 for r in done], float)
            line["roi"] = round(float(ret.sum() / (100 * n)), 4)
            idx = np.random.default_rng(0).integers(0, n, (2000, n))  # レース単位ブートストラップ
            b = ret[idx].sum(1) / (100 * n)
            line["roi_ci95"] = [round(float(np.percentile(b, 2.5)), 4), round(float(np.percentile(b, 97.5)), 4)]
        else:
            line["roi"] = None
        out["line"] = line
        return out
    finally:
        conn.close()


@router.get("/m/paper_win")
def paper_win(days: int = Query(30, ge=1, le=365)):
    since = (_date.today() - timedelta(days=days)).isoformat()
    conn = connect()
    try:
        rows = _q(conn, """SELECT b.race_id, r.race_date, v.name AS venue, r.race_no, b.rule, b.lane,
                                  b.odds, b.ev, b.hit, b.final_odds, b.payout, b.stake, b.settled_at
                           FROM paper_win_bets b JOIN race r ON r.id=b.race_id JOIN venue v ON v.jcd=r.jcd
                           WHERE r.race_date>=? ORDER BY b.decided_at DESC""", (since,))
        agg: dict[str, dict] = {}
        for x in rows:
            if x["settled_at"] is None:
                continue
            a = agg.setdefault(x["rule"], {"rule": x["rule"], "n": 0, "hits": 0, "stake": 0, "payout": 0,
                                            "cum": 0, "peak": 0, "max_dd": 0})
            a["n"] += 1
            a["hits"] += 1 if x["hit"] == 1 else 0
            a["stake"] += x["stake"] or 0
            a["payout"] += x["payout"] or 0
        # 最大ドローダウン(古い順に累積)
        for x in reversed(rows):
            if x["settled_at"] is None:
                continue
            a = agg[x["rule"]]
            a["cum"] += (x["payout"] or 0) - (x["stake"] or 0)
            a["peak"] = max(a["peak"], a["cum"])
            a["max_dd"] = max(a["max_dd"], a["peak"] - a["cum"])
        for a in agg.values():
            a["hit_rate"] = round(a["hits"] / a["n"], 3) if a["n"] else None
            # 2026-12-13（saku 承認）: 300点に届くまでは回収率・収支・最大DDを返さない（途中の数字で判断がぶれないように）
            if a["n"] >= ROI_MIN_BETS:
                a["roi"] = round(a["payout"] / a["stake"], 3) if a["stake"] else None
            else:
                a["roi"] = None
                for k in ("payout", "stake", "cum", "peak", "max_dd"):
                    a.pop(k, None)
        return {"days": days, "roi_min_bets": ROI_MIN_BETS, "summary": list(agg.values()),
                "pending": sum(1 for x in rows if x["settled_at"] is None), "bets": rows[:100]}
    finally:
        conn.close()


# --- 万舟率 2026-12-10 ------------------------------------------------------
_MANSHU_DB = Path(__file__).resolve().parent.parent / "data" / "manshu.db"
_MANSHU_DIMS = {"venue", "grade", "session", "race_no", "race_class", "year", "month", "ym", "all", "venue_session"}
_MANSHU_PERIODS = {"all", "since2020", "last365", "last90", "last30"}


@router.get("/m/manshu")
def manshu(dim: str = "today", period: str = "last365", date: str | None = None):
    """万舟率。dim=today は指定日の開催場ごとに 過去実績(場・場×開催区分) と 当日の途中経過 を返す。"""
    import sqlite3
    if not _MANSHU_DB.exists():
        raise HTTPException(503, "data/manshu.db がありません（analysis/manshu/build_manshu.py を実行）")
    if period not in _MANSHU_PERIODS:
        raise HTTPException(400, "period")
    md = sqlite3.connect(f"file:{_MANSHU_DB}?mode=ro", uri=True)
    md.row_factory = sqlite3.Row
    try:
        meta = {r["k"]: r["v"] for r in md.execute("SELECT k, v FROM meta")}
        base = md.execute("SELECT n, manshu, rate FROM summary WHERE dim='all' AND period=?", (period,)).fetchone()
        out = {"dim": dim, "period": period, "meta": meta, "base": dict(base) if base else None}
        if dim != "today":
            if dim not in _MANSHU_DIMS:
                raise HTTPException(400, "dim")
            per = "all" if dim == "ym" else period
            rows = md.execute("SELECT key, n, manshu, rate, avg_payout FROM summary WHERE dim=? AND period=? ORDER BY key",
                              (dim, per)).fetchall()
            out["rows"] = [dict(r) for r in rows]
            return out
        d = date or _date.today().isoformat()
        conn = connect()
        try:
            live = _q(conn, """SELECT r.jcd, v.name AS venue, MIN(r.close_at) AS first_close, MAX(r.close_at) AS last_close,
                                      COUNT(*) AS races, COUNT(p.amount) AS done, SUM(p.amount>=10000) AS manshu,
                                      MAX(p.amount) AS max_payout
                               FROM race r JOIN venue v ON v.jcd=r.jcd
                               LEFT JOIN payout p ON p.race_id=r.id AND p.bet_type='3t' AND p.amount>0
                               WHERE r.race_date=? GROUP BY r.jcd ORDER BY first_close""", (d,))
        finally:
            conn.close()
        def _sess(f, l):
            if not l: return None
            if l >= "22:00": return "ミッドナイト"
            if l >= "19:30": return "ナイター"
            if f and f < "09:30" and l < "17:00": return "モーニング"
            return "デイ"
        rows = []
        for x in live:
            key = f"{x['jcd']:02d} {x['venue']}"
            ses = _sess(x["first_close"], x["last_close"])
            v = md.execute("SELECT n, rate FROM summary WHERE dim='venue' AND key=? AND period=?", (key, period)).fetchone()
            vs = md.execute("SELECT n, rate FROM summary WHERE dim='venue_session' AND key=? AND period=?",
                            (f"{key}/{ses}", period)).fetchone()
            rows.append({**x, "session": ses, "venue_rate": v["rate"] if v else None, "venue_n": v["n"] if v else 0,
                         "vs_rate": vs["rate"] if vs else None, "vs_n": vs["n"] if vs else 0})
        out["date"] = d
        out["rows"] = rows
        return out
    finally:
        md.close()


# --- ホーム画面に追加（PWA）2026-12-10 -------------------------------------
_FRONT = Path(__file__).resolve().parent.parent / "frontend"
_MANIFEST = {
    "name": "水面読み", "short_name": "水面読み", "lang": "ja",
    "start_url": "/m", "scope": "/m", "display": "standalone",
    "background_color": "#f4f6f9", "theme_color": "#0b3d6e",
    "icons": [{"src": "/m/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
              {"src": "/m/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}],
}
# 画面(/m)だけを「ネット優先・つながらない時は前回の画面」でキャッシュ。APIデータはキャッシュしない。
_SW = """const C='suimen-m-v1';
self.addEventListener('install',e=>{self.skipWaiting();e.waitUntil(caches.open(C).then(c=>c.add('/m')).catch(()=>{}));});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k!==C).map(k=>caches.delete(k)))).then(()=>self.clients.claim()));});
self.addEventListener('fetch',e=>{const u=new URL(e.request.url);
  if(e.request.method!=='GET'||u.origin!==location.origin||u.pathname!=='/m') return;
  e.respondWith(fetch(e.request).then(r=>{const cp=r.clone();caches.open(C).then(c=>c.put('/m',cp));return r;}).catch(()=>caches.match('/m')));});
"""


@router.get("/m/manifest.webmanifest", include_in_schema=False)
def manifest():
    from fastapi.responses import JSONResponse
    return JSONResponse(_MANIFEST, media_type="application/manifest+json")


@router.get("/m/sw.js", include_in_schema=False)
def service_worker():
    from fastapi.responses import Response
    return Response(_SW, media_type="application/javascript",
                    headers={"Service-Worker-Allowed": "/m", **_NO_CACHE})


@router.get("/m/icon-{size}.png", include_in_schema=False)
def icon(size: int):
    p = _FRONT / f"m-icon-{size}.png"
    if size not in (192, 512) or not p.exists():
        raise HTTPException(404)
    return FileResponse(str(p), media_type="image/png")


# ---------- 開催（節）の情報: 大会名・何日目・全何日 ----------
# 公式の出走表ページ（1R）の見出しと日付タブから読む。場×日付で1回だけ取得し、ファイルにも保存。
_SERIES_FILE = Path(__file__).resolve().parent.parent / "data" / "series_cache.json"
_SERIES: dict[str, dict] = {}
_SERIES_FAIL: dict[str, float] = {}


def _series_load():
    import json
    if not _SERIES and _SERIES_FILE.exists():
        try:
            _SERIES.update(json.loads(_SERIES_FILE.read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001
            pass


def _parse_series(html: str, d: str) -> dict | None:
    import re
    m = re.search(r'class="heading2_titleName">(.*?)</h2>', html, re.S)
    tabs = re.findall(r'<li( class="is-active2")?>\s*<(?:a|span) class="tab2_inner"[^>]*>(\d+)月(\d+)日<span>(.*?)</span>', html)
    if not tabs:
        return None
    days = []
    y = int(d[:4])
    for act, mo, da, label in tabs:
        mo, da = int(mo), int(da)
        yy = y - 1 if (mo == 12 and d[5:7] == "01") else (y + 1 if (mo == 1 and d[5:7] == "12") else y)
        days.append({"date": f"{yy:04d}-{mo:02d}-{da:02d}", "label": label.strip(), "active": bool(act)})
    idx = next((i for i, x in enumerate(days) if x["date"] == d), None)
    if idx is None:
        idx = next((i for i, x in enumerate(days) if x["active"]), None)
    return {"title": re.sub(r"\s+", " ", m.group(1)).strip() if m else None,
            "day": (idx + 1) if idx is not None else None, "total": len(days),
            "label": days[idx]["label"] if idx is not None else None,
            "start": days[0]["date"], "end": days[-1]["date"]}


@router.get("/m/series")
def series(jcd: int, date: str):
    import json
    import urllib.request
    from collector.config import RACELIST_URL, USER_AGENT
    _series_load()
    key = f"{jcd}:{date}"
    if key in _SERIES:
        return _SERIES[key]
    if time.time() - _SERIES_FAIL.get(key, 0) < 600:
        return {"error": "取得失敗（10分後に再試行）"}
    url = RACELIST_URL.format(rno=1, jcd=f"{jcd:02d}", hd=date.replace("-", ""))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=20) as r:
            info = _parse_series(r.read().decode("utf-8", "replace"), date)
    except Exception as e:  # noqa: BLE001
        info, err = None, str(e)
    else:
        err = "ページから読めませんでした"
    if not info:
        _SERIES_FAIL[key] = time.time()
        return {"error": err}
    _SERIES[key] = info
    try:
        _SERIES_FILE.parent.mkdir(parents=True, exist_ok=True)
        _SERIES_FILE.write_text(json.dumps(_SERIES, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    return info


# --- /pc をホーム画面アプリにする（PWA）2026-12-10 -------------------------------
# /m のアプリとは別物（id・名前が別）。/pc と /lab の画面だけ「ネット優先・つながらない時は前回の画面」。
_PC_MANIFEST = {
    "id": "/pc", "name": "水面読み", "short_name": "水面読みPC", "lang": "ja",
    "start_url": "/pc", "scope": "/", "display": "standalone",
    "background_color": "#f4f6f9", "theme_color": "#0b3d6e",
    "icons": [{"src": "/m/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
              {"src": "/m/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}],
}
_PC_SW = """const C='suimen-pc-v1',PAGES=['/pc','/lab'];
self.addEventListener('install',e=>{self.skipWaiting();e.waitUntil(caches.open(C).then(c=>c.addAll(PAGES)).catch(()=>{}));});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k.startsWith('suimen-pc-')&&k!==C).map(k=>caches.delete(k)))).then(()=>self.clients.claim()));});
self.addEventListener('fetch',e=>{const u=new URL(e.request.url);
  if(e.request.method!=='GET'||u.origin!==location.origin||!PAGES.includes(u.pathname)) return;
  e.respondWith(fetch(e.request).then(r=>{const cp=r.clone();caches.open(C).then(c=>c.put(u.pathname,cp));return r;}).catch(()=>caches.match(u.pathname)));});
"""


@router.get("/pc/manifest.webmanifest", include_in_schema=False)
def pc_manifest():
    from fastapi.responses import JSONResponse
    return JSONResponse(_PC_MANIFEST, media_type="application/manifest+json")


@router.get("/pc/sw.js", include_in_schema=False)
def pc_service_worker():
    from fastapi.responses import Response
    return Response(_PC_SW, media_type="application/javascript",
                    headers={"Service-Worker-Allowed": "/", **_NO_CACHE})


@router.get("/m/manshu_ai")
def manshu_ai(date: str | None = None, race_id: int | None = None):
    """AI万舟率（表示専用。購入ルール・本番モデルとは無関係）。1分キャッシュ。"""
    from ml import manshu_ai as _mai
    conn = connect()
    try:
        if race_id:
            races = _q(conn, """SELECT r.id, r.jcd, v.name AS venue, r.race_no, r.close_at FROM race r JOIN venue v ON v.jcd=r.jcd
                                WHERE r.id=?""", (race_id,))
        else:
            races = _q(conn, """SELECT r.id, r.jcd, v.name AS venue, r.race_no, r.close_at FROM race r JOIN venue v ON v.jcd=r.jcd
                                WHERE r.race_date=? ORDER BY r.close_at""", (date or _date.today().isoformat(),))
        ids = [r["id"] for r in races]
        try:
            pred = _mai.predict(conn, ids) if ids else {}
        except Exception as e:
            raise HTTPException(503, f"AI万舟率を計算できません: {e}")
        pay = {}
        if ids:
            q = ",".join("?" * len(ids))
            for rid, amt in conn.execute(f"SELECT race_id, MAX(amount) FROM payout WHERE bet_type='3t' AND amount>0 AND race_id IN ({q}) GROUP BY race_id", ids):
                pay[rid] = amt
        base = None
        for r in races:
            x = pred.get(r["id"]) or {}
            r["p"] = x.get("p"); r["stage"] = x.get("stage"); base = base or x.get("base")
            r["payout3t"] = pay.get(r["id"])
        return {"base": base, "rows": races,
                "note": "出走表(+展示)から3連単1万円以上になる確率を予測。2017-2025のレースで学習・ウォークフォワード検証済み。表示専用。"}
    finally:
        conn.close()


@router.get("/m/hitrate")
def hitrate(date: str | None = None):
    """各レースの「AI上位N点を買ったときの推定的中率」(N=1..20の累積)。表示専用。1分キャッシュ。
    的中率は analysis/hitrate/ で較正（2026-10学習→11-12月検証）した値。"""
    from ml import hitrate as _hr
    from ml.trifecta import COMBOS
    d = date or _date.today().isoformat()
    conn = connect()
    try:
        races = _q(conn, """SELECT r.id, r.jcd, v.name AS venue, r.race_no, r.close_at, r.grade_class FROM race r JOIN venue v ON v.jcd=r.jcd
                            WHERE r.race_date=? ORDER BY r.close_at, r.jcd""", (d,))
        ids = [r["id"] for r in races]
        try:
            pred = _hr.day_hitrates(conn, ids) if ids else {}
        except Exception as e:
            raise HTTPException(503, f"推定的中率を計算できません: {e}")
        res3 = {}
        if ids:
            ph = ",".join("?" * len(ids))
            for r in _q(conn, f"SELECT race_id, combo, amount FROM payout WHERE bet_type='3t' AND race_id IN ({ph})", ids):
                res3.setdefault(r["race_id"], r)
        rows = []
        for r in races:
            x = pred.get(r["id"])
            p3 = res3.get(r["id"])
            r["stage"] = x["stage"] if x else None
            r["cum"] = x["cum"] if x else None
            r["top"] = [t["combo"] for t in x["top"][:10]] if x else None
            r["result_3t"] = p3["combo"] if p3 else None
            r["payout_3t"] = p3["amount"] if p3 else None
            # 決着した組がAIの何番目だったか（上位20外は None）
            r["ai_rank"] = (next((i + 1 for i, t in enumerate(x["top"]) if t["combo"] == p3["combo"]), None) if (x and p3) else None)
            rows.append(r)
        return {"date": d, "now": datetime.now().strftime("%H:%M:%S"), "rows": rows,
                "note": "AIの上位N点を買ったときに当たる確率の推定。2026年10月で較正し11〜12月で検証（予測と実際の差はおおむね±3ポイント）。表示専用。"}
    finally:
        conn.close()


@router.get("/m/manshu_rno")
def manshu_rno(jcd: int, period: str = "last365"):
    """場ごとの1〜12R別 万舟率（data/manshu.db の races から集計）。2026-12-10 追加"""
    import sqlite3
    if not _MANSHU_DB.exists():
        raise HTTPException(503, "data/manshu.db がありません")
    if period not in _MANSHU_PERIODS:
        raise HTTPException(400, "period")
    md = sqlite3.connect(f"file:{_MANSHU_DB}?mode=ro", uri=True)
    md.row_factory = sqlite3.Row
    try:
        last = md.execute("SELECT max(date) FROM races").fetchone()[0]
        w = {"all": "1", "since2020": "date>='2020-01-01'", "last365": f"date>date('{last}','-365 day')",
             "last90": f"date>date('{last}','-90 day')", "last30": f"date>date('{last}','-30 day')"}[period]
        rows = [dict(r) for r in md.execute(f"""SELECT race_no, count(*) n, sum(manshu) manshu, round(avg(manshu)*100,2) rate,
                                                 round(avg(payout3t)) avg_payout, max(payout3t) max_payout
                                               FROM races WHERE jcd=? AND {w} GROUP BY race_no ORDER BY race_no""", (jcd,))]
        tot = md.execute(f"SELECT count(*) n, round(avg(manshu)*100,2) rate, max(venue) venue FROM races WHERE jcd=? AND {w}", (jcd,)).fetchone()
        return {"jcd": jcd, "period": period, "venue": tot["venue"], "n": tot["n"], "rate": tot["rate"], "rows": rows}
    finally:
        md.close()


@router.get("/notice.js", include_in_schema=False)
def notice_js():
    """ご利用にあたって（/pc・/lab 共通の初回同意）。2026-12-10"""
    return FileResponse(str(_FRONT / "notice.js"), media_type="application/javascript", headers=_NO_CACHE)


@router.get("/common.css", include_in_schema=False)
def common_css():
    """/m・/pc・/lab 共通のデザイントークンと部品。2026-12-13 UI刷新 第1段階"""
    return FileResponse(str(_FRONT / "common.css"), media_type="text/css", headers=_NO_CACHE)


@router.get("/common.js", include_in_schema=False)
def common_js():
    """/m・/pc・/lab 共通の表示部品（状態表示・スケルトン・再試行）。2026-12-13"""
    return FileResponse(str(_FRONT / "common.js"), media_type="application/javascript", headers=_NO_CACHE)
