"""スマホ用画面(/m)向けの軽量API。2026-12-10 追加。表示専用で購入処理は持たない。

GET /m                  スマホ画面(frontend/m.html)
GET /m/board?date=      締切順のレース一覧＋paper/paper_f/paper_win の判断・精算
GET /m/signals?ids=     指定レースの注目信号(ml.alerts.compute_signals)。1分キャッシュ
GET /m/race/{race_id}   出走表＋AI確率＋3連単候補(確率順・最新オッズ・EV)＋paper判断
GET /m/paper_win?days=  単勝paper記録の集計と明細
"""
from __future__ import annotations

import time
from datetime import date as _date, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from collector.db import connect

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
        finally:
            conn.close()
    except Exception:
        pass


import threading as _threading  # noqa: E402
_threading.Thread(target=_warmup, name="mobile-warmup", daemon=True).start()


def _q(conn, sql, params=()):
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    except Exception:  # paper_f 等のテーブル未作成時
        return []


@router.get("/m", include_in_schema=False)
def mobile_page():
    if not M_HTML.exists():
        raise HTTPException(404, "frontend/m.html がありません")
    return FileResponse(str(M_HTML), media_type="text/html; charset=utf-8", headers=_NO_CACHE)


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
def race(race_id: int, top: int = 20):
    import numpy as np
    from ml.ev import latest_odds_board
    from ml.trifecta import trifecta_probs
    conn = connect()
    try:
        head = _q(conn, """SELECT r.id, r.race_date, r.jcd, v.name AS venue, r.race_no, r.close_at, r.grade_class
                           FROM race r JOIN venue v ON v.jcd=r.jcd WHERE r.id=?""", (race_id,))
        if not head:
            raise HTTPException(404, "race not found")
        prog = _q(conn, """SELECT pe.lane, pe.name, pe.grade, pe.nat_win, pe.loc_win, pe.motor_top2,
                                  be.exhibition, be.ex_st, be.ex_course
                           FROM program_entry pe LEFT JOIN before_entry be
                             ON be.race_id=pe.race_id AND be.lane=pe.lane
                           WHERE pe.race_id=? ORDER BY pe.lane""", (race_id,))
        if not prog:  # before_entry に st 列が無い場合の保険
            prog = _q(conn, """SELECT lane, name, grade, nat_win, loc_win, motor_top2 FROM program_entry
                               WHERE race_id=? ORDER BY lane""", (race_id,))
        stage = "post" if any(p.get("exhibition") for p in prog) else "pre"
        ai, cands, err = None, [], None
        try:
            from ml.predict import predict_race
            ai = predict_race(conn, race_id, stage=stage)
            boats = (ai or {}).get("boats") or []
            if len(boats) == 6:
                p = np.array([b["win_prob"] for b in sorted(boats, key=lambda b: b["lane"])])
                combos, tri = trifecta_probs(p)
                odds = latest_odds_board(conn, race_id)
                order = np.argsort(-tri)[:max(1, min(top, 120))]
                for k in order:
                    c = combos[k]
                    o = odds.get(c)
                    cands.append({"combo": c, "prob": round(float(tri[k]), 4), "odds": o,
                                  "ev": round(float(tri[k]) * o, 3) if o else None})
        except Exception as e:
            err = str(e)
        odds3 = latest_odds_board(conn, race_id)
        win = latest_odds_board(conn, race_id, "win")
        board_at = conn.execute("SELECT MAX(fetched_at) FROM odds_ts WHERE race_id=? AND bet_type='3t'", (race_id,)).fetchone()[0]
        return {
            "race": head[0], "stage": stage, "entries": prog,
            "ai": ai, "ai_error": err, "candidates": cands,
            "odds_3t": odds3, "odds_win": win, "odds_at": board_at,
            "signals": _signals(conn, race_id),
            "result": _q(conn, "SELECT lane, rank FROM result WHERE race_id=? ORDER BY rank", (race_id,)),
            "payout": _q(conn, "SELECT bet_type, combo, amount FROM payout WHERE race_id=?", (race_id,)),
            "paper": _q(conn, "SELECT combo, odds, ev, hit, payout FROM paper_bets WHERE race_id=?", (race_id,)),
            "paper_f": _q(conn, "SELECT combo, odds, ev, hit, payout FROM paper_f_bets WHERE race_id=?", (race_id,)),
            "paper_win": _q(conn, "SELECT rule, lane, odds, ev, hit, final_odds, payout FROM paper_win_bets WHERE race_id=?", (race_id,)),
        }
    finally:
        conn.close()


@router.get("/m/paper_win")
def paper_win(days: int = 30):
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
            a["roi"] = round(a["payout"] / a["stake"], 3) if a["stake"] else None
            a["hit_rate"] = round(a["hits"] / a["n"], 3) if a["n"] else None
        return {"days": days, "summary": list(agg.values()),
                "pending": sum(1 for x in rows if x["settled_at"] is None), "bets": rows[:100]}
    finally:
        conn.close()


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
