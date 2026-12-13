"""配信層(FastAPI)。蓄積データをJSONで返す。

起動:
  pip install fastapi uvicorn
  uvicorn api.server:app --reload
主要エンドポイント:
  GET /races?date=YYYY-MM-DD[&jcd=24]
  GET /races/{race_id}                  # 番組表+結果+気象
  GET /races/{race_id}/odds?bet_type=3t # オッズ時系列(最新+推移)
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from typing import Literal  # noqa: E402

from fastapi import FastAPI, Header, HTTPException, Query  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse, HTMLResponse  # noqa: E402
from api.common import board_meta, connect  # noqa: E402  busy_timeout 付き接続

app = FastAPI(title="水面読みコレクター API", version="0.1")

# 2026-12-13 レビュー対応: CORS 全許可をやめた。画面は同じオリジン（/ /pc /m /lab）から読むので不要。
# 別オリジンから使う場合だけ、環境変数 SUIMEN_CORS_ORIGINS にカンマ区切りで指定する。
import os  # noqa: E402
_CORS = [o.strip() for o in os.environ.get("SUIMEN_CORS_ORIGINS", "").split(",") if o.strip()]
if _CORS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_CORS,
        allow_methods=["GET", "POST"],
        allow_headers=["X-Suimen"],
    )


def _require_header(x_suimen: str | None):
    """副作用のある POST は独自ヘッダ必須。別サイトのフォーム送信等（ヘッダを付けられない）を弾く。"""
    if x_suimen != "1":
        raise HTTPException(403, "X-Suimen ヘッダが必要です")


# スマホ用画面(/m)と軽量API。2026-12-10 追加（表示専用）
from api.mobile import router as _mobile_router  # noqa: E402
app.include_router(_mobile_router)
from api.lab import router as _lab_router  # noqa: E402  分析ページ /lab
app.include_router(_lab_router)


def _rows(sql, params=()):
    conn = connect()
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


# 水面読み本体を同一オリジンで配信（file:// のorigin=null問題とCORSを完全回避）。
# suimen-yomi.html をこのプロジェクト直下に置けば http://localhost:8000/ で開ける。
# 別の場所に置く場合は環境変数 SUIMEN_HTML でフルパスを指定。
import os  # noqa: E402
HTML_PATH = os.environ.get("SUIMEN_HTML", str(ROOT / "suimen-yomi.html"))


@app.get("/", response_class=HTMLResponse)
def index():
    no_cache = {"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"}
    if os.path.exists(HTML_PATH):
        return FileResponse(HTML_PATH, media_type="text/html; charset=utf-8", headers=no_cache)
    return HTMLResponse(
        "<meta charset='utf-8'><p style='font-family:sans-serif'>"
        "suimen-yomi.html が見つかりません。<br>"
        f"このファイルをプロジェクト直下（{ROOT}）に置くか、"
        "環境変数 SUIMEN_HTML にフルパスを設定してください。</p>",
        status_code=404, headers=no_cache,
    )


@app.get("/races")
def list_races(date: str = Query(..., description="YYYY-MM-DD"), jcd: int | None = None):
    if jcd is None:
        return _rows(
            """SELECT r.*, v.name AS venue FROM race r JOIN venue v ON v.jcd=r.jcd
               WHERE race_date=? ORDER BY r.jcd, r.race_no""", (date,))
    return _rows(
        """SELECT r.*, v.name AS venue FROM race r JOIN venue v ON v.jcd=r.jcd
           WHERE race_date=? AND r.jcd=? ORDER BY r.race_no""", (date, jcd))


@app.get("/races/{race_id}")
def race_detail(race_id: int):
    head = _rows(
        """SELECT r.*, v.name AS venue FROM race r JOIN venue v ON v.jcd=r.jcd
           WHERE r.id=?""", (race_id,))
    if not head:
        raise HTTPException(404, "race not found")
    return {
        "race": head[0],
        "condition": (_rows("SELECT * FROM race_condition WHERE race_id=?", (race_id,)) or [None])[0],
        "before": (_rows("SELECT * FROM before_info WHERE race_id=?", (race_id,)) or [None])[0],
        "before_entries": _rows("SELECT * FROM before_entry WHERE race_id=? ORDER BY lane", (race_id,)),
        "program": _rows(
            """SELECT pe.*,
                      r.win_rate AS racer_win_rate, r.top2_rate AS racer_top2_rate,
                      r.avg_st AS racer_avg_st, r.cur_index AS racer_index,
                      rcs.entries        AS course_entries,
                      rcs.top2_rate      AS course_top2_rate,
                      rcs.avg_st         AS course_avg_st,
                      rcs.avg_start_order AS course_avg_start_order,
                      rcs.firsts         AS course_firsts
               FROM program_entry pe
               LEFT JOIN racer r ON r.reg_no = pe.reg_no
               LEFT JOIN racer_course_stats rcs
                      ON rcs.reg_no = pe.reg_no AND rcs.course = pe.lane
               WHERE pe.race_id=? ORDER BY pe.lane""", (race_id,)),
        "result": _rows("SELECT * FROM result WHERE race_id=? ORDER BY lane", (race_id,)),
        "payout": _rows("SELECT bet_type, combo, amount FROM payout WHERE race_id=?", (race_id,)),
    }


@app.get("/racers/{reg_no}")
def racer_detail(reg_no: int):
    r = _rows("SELECT * FROM racer WHERE reg_no=?", (reg_no,))
    if not r:
        raise HTTPException(404, "racer not found")
    return {
        "racer": r[0],
        "courses": _rows(
            "SELECT * FROM racer_course_stats WHERE reg_no=? ORDER BY course", (reg_no,)),
    }


@app.get("/races/{race_id}/before")
def race_before(race_id: int):
    info = _rows("SELECT * FROM before_info WHERE race_id=?", (race_id,))
    return {
        "info": info[0] if info else None,
        "entries": _rows("SELECT * FROM before_entry WHERE race_id=? ORDER BY lane", (race_id,)),
    }


@app.get("/races/{race_id}/odds")
def race_odds(race_id: int, bet_type: str = "3t"):
    # 最新スナップショット
    latest = _rows(
        """SELECT combo, odds, fetched_at FROM odds_ts
           WHERE race_id=? AND bet_type=?
             AND fetched_at=(SELECT MAX(fetched_at) FROM odds_ts
                             WHERE race_id=? AND bet_type=?)
           ORDER BY odds""",
        (race_id, bet_type, race_id, bet_type))
    # 取得時刻の一覧(推移の粒度)
    snaps = _rows(
        """SELECT DISTINCT fetched_at FROM odds_ts
           WHERE race_id=? AND bet_type=? ORDER BY fetched_at""",
        (race_id, bet_type))
    return {"bet_type": bet_type, "snapshots": [s["fetched_at"] for s in snaps],
            "latest": latest}


def _latest_odds(race_id: int, bet_type: str) -> dict:
    rows = _rows(
        """SELECT combo, odds FROM odds_ts
           WHERE race_id=? AND bet_type=?
             AND fetched_at=(SELECT MAX(fetched_at) FROM odds_ts
                             WHERE race_id=? AND bet_type=?)""",
        (race_id, bet_type, race_id, bet_type))
    return {r["combo"]: r["odds"] for r in rows}


import time as _time  # noqa: E402
_SETSU_CACHE: dict = {}
_BEFORE_TRY: dict = {}
_NIGE_CACHE: dict = {"t": 0.0, "d": {}}


def _nige_counts() -> dict:
    """選手ごとの「逃げ」1着回数（result 全体）。全選手分を1クエリで集計し1時間キャッシュ。
    2026-12-10: 以前は選手ごとに result を全件走査しており、出走表1回の取得に約20秒かかっていた。"""
    if _time.time() - _NIGE_CACHE["t"] > 3600 or not _NIGE_CACHE["d"]:
        conn = connect()
        try:
            _NIGE_CACHE["d"] = {r[0]: r[1] for r in conn.execute(
                "SELECT reg_no, COUNT(*) FROM result WHERE kimarite='逃げ' GROUP BY reg_no")}
            _NIGE_CACHE["t"] = _time.time()
        finally:
            conn.close()
    return _NIGE_CACHE["d"]


import threading as _threading  # noqa: E402
_threading.Thread(target=lambda: _nige_counts(), daemon=True).start()  # 起動時に先読み


def _setsu_ex_rank_avg(jcd: int, race_date: str, current_race_id: int) -> dict[int, float]:
    """同会場の連続開催(節)における各選手の「展示タイム順位(レース内, 1=最速)」の平均。

    節 = race_date を終端とする連続日ブロック。直前情報(展示タイム)がある
    レースだけで集計し、当該レース自身は除外。戻り値 reg_no -> 平均順位(小数2)。
    直前情報が無い期間は歯抜けになる（該当選手が無ければキーも無い）。
    """
    from collections import defaultdict
    from datetime import date, timedelta
    d0 = date.fromisoformat(race_date)
    conn = connect()
    try:
        dates = [r["race_date"] for r in conn.execute(
            "SELECT DISTINCT race_date FROM race WHERE jcd=? AND race_date<=? "
            "AND race_date>=? ORDER BY race_date DESC",
            (jcd, race_date, (d0 - timedelta(days=14)).isoformat()))]
        # race_date から連続する日だけを節とみなす（1日でも空けば境界）
        setsu_start, prev = race_date, d0
        for ds in dates:
            dd = date.fromisoformat(ds)
            if dd == d0:
                continue
            if (prev - dd).days == 1:
                setsu_start, prev = ds, dd
            else:
                break
        key = (jcd, setsu_start, race_date)
        hit = _SETSU_CACHE.get(key)
        if hit and _time.time() - hit[0] < 120:
            all_rows = hit[1]
        else:
            all_rows = [dict(r) for r in conn.execute(
                """SELECT be.race_id AS rid, pe.reg_no AS reg, be.exhibition AS ex
                   FROM before_entry be
                   JOIN program_entry pe ON pe.race_id=be.race_id AND pe.lane=be.lane
                   JOIN race r ON r.id=be.race_id
                   WHERE r.jcd=? AND r.race_date BETWEEN ? AND ?
                     AND be.exhibition IS NOT NULL""",
                (jcd, setsu_start, race_date)).fetchall()]
            _SETSU_CACHE[key] = (_time.time(), all_rows)
        rows = [r for r in all_rows if r["rid"] != current_race_id]
    finally:
        conn.close()
    by_race: dict[int, list] = defaultdict(list)
    for row in rows:
        by_race[row["rid"]].append((row["reg"], row["ex"]))
    ranks: dict[int, list] = defaultdict(list)
    for lst in by_race.values():
        for i, (reg, _t) in enumerate(sorted(lst, key=lambda x: x[1]), 1):
            ranks[reg].append(i)
    return {reg: round(sum(v) / len(v), 2) for reg, v in ranks.items()}


@app.get("/races/{race_id}/predict")
def race_predict(race_id: int, stage: Literal["pre", "post"] = "pre"):
    """AI予測: 1着確率(AI評価)・AI3連対率(top1/2/3)・AI展開予想(決まり手 今レース/場平均)。

    stage=pre(締切前) / post(展示後)。モデル未学習や決まり手未取込は
    レスポンス内の error / kimarite_available で通知する。
    """
    from ml.predict import predict_race
    conn = connect()
    try:
        return predict_race(conn, race_id, stage=stage)
    except FileNotFoundError as e:
        raise HTTPException(503, f"モデル未整備: {e}")
    finally:
        conn.close()


@app.get("/forecast/summary")
def forecast_summary(days: int = Query(30, ge=1, le=365)):
    """フォワード検証の集計: 直近N日の本命的中率・3連単的中率・回収率＋直近明細。読むだけ（突合しない）。"""
    from ml.forecast import summary
    conn = connect()
    try:
        return summary(conn, days=days, match=False)
    finally:
        conn.close()


@app.post("/forecast/summary")
def forecast_summary_match(days: int = Query(30, ge=1, le=365),
                           x_suimen: str | None = Header(None)):
    """結果が出た未突合の予想を突合（DB 書き込み）してから集計を返す。2026-12-13 に GET から分離。"""
    _require_header(x_suimen)
    from ml.forecast import summary
    conn = connect()
    try:
        return summary(conn, days=days, match=True)
    finally:
        conn.close()


@app.get("/venues/{jcd}/tide")
def venue_tide(jcd: int, at: str | None = None):
    """会場コード指定で任意時刻(ISO, 省略時は現在時刻)の潮の状態を返す。"""
    from datetime import datetime as _dt
    from collector.tide import get_tide_state
    try:
        when = _dt.fromisoformat(at) if at else _dt.now()
    except ValueError:
        raise HTTPException(400, "at は ISO 形式（例 2026-12-13T15:30）で指定してください")
    try:
        st = get_tide_state(jcd, when)
    except Exception as e:
        raise HTTPException(502, f"潮汐データ取得失敗: {e}")
    if st is None:
        return {"jcd": jcd, "tide_applicable": False, "tide": None}
    return {"jcd": jcd, "tide_applicable": True, "at": when.isoformat(), "tide": {
        "phase": st.phase, "level_cm": st.level_cm,
        "prev_event": st.prev_event, "prev_time": st.prev_time,
        "next_event": st.next_event, "next_time": st.next_time,
        "moon_title": st.moon_title,
    }}


@app.get("/venues/{jcd}/characteristics")
def venue_characteristics(jcd: int):
    rows = _rows("SELECT * FROM venue_characteristics WHERE jcd=?", (jcd,))
    if not rows:
        raise HTTPException(404, "characteristics not found")
    return rows[0]


@app.get("/races/{race_id}/suimen")
def race_for_suimen_get(race_id: int):
    """読むだけ（DB に書かない）。過去レースのバックテストもこちらを使う。"""
    return race_for_suimen(race_id, fetch_before=False)


@app.post("/races/{race_id}/suimen")
def race_for_suimen_post(race_id: int, x_suimen: str | None = Header(None)):
    """直前情報が未収集なら公式ページから取得・保存してから返す（DB 書き込みあり）。2026-12-13 に GET から分離。"""
    _require_header(x_suimen)
    return race_for_suimen(race_id, fetch_before=True)


def race_for_suimen(race_id: int, fetch_before: bool = False):
    """水面読み向けアダプタ: モデル入力特徴量＋最新オッズを1発で返す。

    各艇: 得点率(勝率)/当日展示タイム/モーター2連率/コース別1着率/進入コース ほか。
    貼り付けパーサを経由せず、この JSON を直接入力欄へ流し込める。
    """
    head = _rows(
        """SELECT r.id, r.race_date, r.jcd, v.name AS venue, r.race_no,
                  r.grade_class, r.distance_m, r.pit_fixed, r.close_at
           FROM race r JOIN venue v ON v.jcd=r.jcd WHERE r.id=?""", (race_id,))
    if not head:
        raise HTTPException(404, "race not found")

    # 直前情報が未収集なら、公式beforeinfoページからその場で取得して保存する。
    # 公式ページは過去日でも公開されているため、過去レースでも本物の
    # 展示タイム・展示ST・展示進入が手に入る（取得結果はDBに保存され次回以降は即応）。
    r0 = head[0]
    has_before = _rows(
        "SELECT COUNT(*) AS n FROM before_entry WHERE race_id=? AND exhibition IS NOT NULL",
        (race_id,))[0]["n"]
    # 2026-12-10: 展示前（当日・締切30分より前）は公式にまだ無いので取りに行かない。
    # 取りに行った直後(60秒以内)の同じレースも再取得しない（1回約9秒かかり、出走表表示が遅くなっていた）。
    if not fetch_before:
        has_before = -1
    if has_before == 0:
        try:
            from datetime import datetime as _dt2, timedelta as _td2
            if r0["close_at"] and r0["race_date"] == _dt2.now().date().isoformat():
                hh, mm = r0["close_at"].split(":")
                if _dt2.now() < _dt2.now().replace(hour=int(hh), minute=int(mm), second=0) - _td2(minutes=30):
                    has_before = -1
            if has_before == 0 and _time.time() - _BEFORE_TRY.get(race_id, 0) < 60:
                has_before = -1
        except Exception:
            pass
    if has_before == 0:
        _BEFORE_TRY[race_id] = _time.time()
        try:
            from collector.realtime import snapshot_before
            conn = connect()
            try:
                hd = r0["race_date"].replace("-", "")
                snapshot_before(conn, race_id, r0["jcd"], r0["race_no"], hd)
            finally:
                conn.close()
        except Exception:
            pass  # 取得不可(未公開・通信断)ならK確定値フォールバックに任せる

    # 気象: 直前情報(before_info=締切前の実測)のみ。
    # 2026-12-13: 競走成績(race_condition=レース後の値)での補完をやめた（過去レース検証に未来情報が混ざるため）。
    bi = _rows("SELECT * FROM before_info WHERE race_id=?", (race_id,))
    if bi:
        b = bi[0]
        condition = {"source": "before", "weather": b["weather"],
                     "wind_dir": b["wind_dir"], "wind_speed_m": b["wind_speed_m"],
                     "wave_cm": b["wave_cm"], "temp_c": b["temp_c"],
                     "water_temp_c": b["water_temp_c"]}
    else:
        condition = None

    boats = _rows(
        """SELECT pe.lane, pe.reg_no, pe.name, pe.grade,
                  pe.nat_win, pe.nat_top2, pe.loc_win, pe.loc_top2,
                  pe.motor_no, pe.motor_top2, pe.boat_no, pe.boat_top2,
                  r.win_rate AS period_win_rate, r.avg_st AS racer_avg_st,
                  r.cur_index AS racer_index,
                  rcs.entries AS course_entries, rcs.firsts AS course_firsts,
                  rcs.top2_rate AS course_top2_rate, rcs.avg_st AS course_avg_st,
                  rcs.avg_start_order AS course_avg_start_order,
                  be.exhibition AS ex_exhibition, be.tilt, be.ex_course, be.ex_st
           FROM program_entry pe
           LEFT JOIN racer r ON r.reg_no = pe.reg_no
           LEFT JOIN racer_course_stats rcs
                  ON rcs.reg_no = pe.reg_no AND rcs.course = pe.lane
           LEFT JOIN before_entry be ON be.race_id = pe.race_id AND be.lane = pe.lane
           WHERE pe.race_id=? ORDER BY pe.lane""", (race_id,))

    for b in boats:
        # コース別1着率(枠なりコース) = 1着数 / 進入回数 * 100
        ce, cf = b.get("course_entries"), b.get("course_firsts")
        b["course_first_rate"] = round(cf / ce * 100, 1) if ce and cf is not None else None
        # ファン手帳のコース別着回数から全国集計（3連対率・安定率・出遅率を1クエリで）
        #   nat_top3   = (1+2+3着)/出走 *100  … 全国3連対率
        #   stability  = (1+2着)/出走 *100    … 安定率(=全国2連対率)
        #   late_rate  = (L0+L1)/出走 *100    … 出遅率(出遅れL回数/出走)
        agg = _rows(
            """SELECT SUM(COALESCE(firsts,0)+COALESCE(seconds,0)+COALESCE(thirds,0)) AS top3,
                      SUM(COALESCE(firsts,0)+COALESCE(seconds,0)) AS top2,
                      SUM(COALESCE(l0,0)+COALESCE(l1,0)) AS late,
                      SUM(COALESCE(entries,0)) AS starts
               FROM racer_course_stats WHERE reg_no=?""", (b["reg_no"],))
        a0 = agg[0] if agg else {}
        starts = a0.get("starts")
        b["nat_top3"] = round(a0["top3"] / starts * 100, 1) if starts else None
        b["stability_rate"] = round(a0["top2"] / starts * 100, 1) if starts else None
        b["late_rate"] = round(a0["late"] / starts * 100, 1) if starts else None
        # 逃げ回数: この選手が1着を決まり手「逃げ」で取った回数（DB蓄積の全K成績から）
        # kimarite列は init_db 実行後に追加されるため、未マイグレーションDBでは None を返す。
        try:
            b["nige_count"] = _nige_counts().get(b["reg_no"], 0)
        except Exception:
            b["nige_count"] = None
        # 展示タイム・進入: 直前情報(締切前の実測)のみ。無ければ展示なし・枠なり。
        # 2026-12-13: 確定成績(result)での補完をやめた（過去レース検証に未来情報が混ざるため）。
        exhibition = b["ex_exhibition"]
        entry_course = b["ex_course"] or b["lane"]
        b["exhibition"] = exhibition  # 後方互換(トップレベルにも保持)
        # 展示ST(ex_st)は直前情報の実測のみ。本番ST(res.start_timing)は結果情報のため
        # 「当日ST」欄には決して混入させない(過去レース検証時のリーク防止)。
        # モデルの主要入力（明示キー）
        b["features"] = {
            "tokuten_rate": b["nat_win"],          # 得点率(勝率) …学習は全国勝率
            "exhibition": exhibition,               # 当日展示タイム(直前情報のみ)
            "motor_top2": b["motor_top2"],          # モーター2連率
            "nat_top3": b["nat_top3"],              # 全国3連対率(2〜3着予測で効く)
            "stability_rate": b["stability_rate"],  # 安定率(全国2連対率)
            "late_rate": b["late_rate"],            # 出遅率(出遅れ/出走)
            "nige_count": b["nige_count"],          # 逃げ回数(DB蓄積のK成績から)
            "course_first_rate": b["course_first_rate"],  # コース別1着率(本物)
            "entry_course": entry_course,           # 進入(直前情報→枠なり)
        }

    # 展示順位: このレース内の展示タイム順位(1=最速)＋節間平均(同会場連続開催の平均順位)
    ex_order = sorted([(b["lane"], b["exhibition"]) for b in boats
                       if b.get("exhibition") is not None], key=lambda x: x[1])
    rank_of = {lane: i for i, (lane, _t) in enumerate(ex_order, 1)}
    setsu_avg = _setsu_ex_rank_avg(r0["jcd"], r0["race_date"], race_id)
    for b in boats:
        b["exhibition_rank"] = rank_of.get(b["lane"])
        b["ex_rank_setsu_avg"] = setsu_avg.get(b["reg_no"])
        b["features"]["exhibition_rank"] = b["exhibition_rank"]
        b["features"]["ex_rank_setsu_avg"] = b["ex_rank_setsu_avg"]

    # 潮汐: そのレースの締切時刻(=施行時間帯)における上げ潮/下げ潮・満潮/干潮。
    # 淡水場や締切時刻不明・API不通の場合はNone(フロント側は欄を出さない)。
    tide = None
    if r0["close_at"]:
        try:
            from datetime import datetime as _dt
            from collector.tide import get_tide_state
            hh, mm = r0["close_at"].split(":")
            when = _dt.fromisoformat(r0["race_date"]).replace(hour=int(hh), minute=int(mm))
            st = get_tide_state(r0["jcd"], when)
            if st:
                tide = {
                    "phase": st.phase, "level_cm": st.level_cm,
                    "prev_event": st.prev_event, "prev_time": st.prev_time,
                    "next_event": st.next_event, "next_time": st.next_time,
                    "moon_title": st.moon_title,
                }
        except Exception:
            pass  # 潮汐対象外の場・取得不可時は静かにNoneのまま

    return {
        "race": head[0],
        "venue_characteristics": (_rows(
            "SELECT water_type, tide_impact, floodgate, river_flow, notes "
            "FROM venue_characteristics WHERE jcd=?", (r0["jcd"],)) or [None])[0],
        "tide": tide,
        "condition": condition,
        "boats": boats,
        "odds": {bt: _latest_odds(race_id, bt)
                 for bt in ("3t", "3f", "2t", "2f", "k", "win", "place")},
        "odds_meta": _odds_meta(race_id, r0["race_date"], r0["close_at"]),
        # 選手の勝率・コース別成績・逃げ回数は「今の値」（過去時点の値ではない）。過去レースに当てはめると未来情報を含む。
        "asof_note": "選手成績・コース別成績・逃げ回数は現在の値。過去レースの検証では未来情報を含む参考値。",
    }


def _odds_meta(race_id: int, race_date, close_at) -> dict:
    conn = connect()
    try:
        return {bt: board_meta(conn, race_id, bt, race_date, close_at) for bt in ("3t", "win")}
    finally:
        conn.close()
