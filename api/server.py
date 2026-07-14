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

from fastapi import FastAPI, HTTPException, Query  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse, HTMLResponse  # noqa: E402
from collector.db import connect  # noqa: E402

app = FastAPI(title="水面読みコレクター API", version="0.1")

# 水面読み(ブラウザのHTML/JS)から直接fetchできるようCORSを許可。
# 本番で公開する場合は allow_origins を実際のオリジンに絞ること。
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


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


@app.get("/venues/{jcd}/tide")
def venue_tide(jcd: int, at: str | None = None):
    """会場コード指定で任意時刻(ISO, 省略時は現在時刻)の潮の状態を返す。"""
    from datetime import datetime as _dt
    from collector.tide import get_tide_state
    when = _dt.fromisoformat(at) if at else _dt.now()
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
def race_for_suimen(race_id: int):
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
    if has_before == 0:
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

    # 気象: 直前情報(before_info=締切前の実測)を優先、無ければ競走成績(race_condition)
    bi = _rows("SELECT * FROM before_info WHERE race_id=?", (race_id,))
    rc = _rows("SELECT * FROM race_condition WHERE race_id=?", (race_id,))
    if bi:
        b = bi[0]
        condition = {"source": "before", "weather": b["weather"],
                     "wind_dir": b["wind_dir"], "wind_speed_m": b["wind_speed_m"],
                     "wave_cm": b["wave_cm"], "temp_c": b["temp_c"],
                     "water_temp_c": b["water_temp_c"]}
    elif rc:
        c = rc[0]
        condition = {"source": "result", "weather": c["weather"],
                     "wind_dir": c["wind_dir"], "wind_speed_m": c["wind_speed_m"],
                     "wave_cm": c["wave_cm"], "temp_c": None, "water_temp_c": None}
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
                  be.exhibition AS ex_exhibition, be.tilt, be.ex_course, be.ex_st,
                  res.exhibition AS res_exhibition, res.entry_course AS res_entry_course,
                  res.start_timing AS res_start_timing, res.rank AS res_rank
           FROM program_entry pe
           LEFT JOIN racer r ON r.reg_no = pe.reg_no
           LEFT JOIN racer_course_stats rcs
                  ON rcs.reg_no = pe.reg_no AND rcs.course = pe.lane
           LEFT JOIN before_entry be ON be.race_id = pe.race_id AND be.lane = pe.lane
           LEFT JOIN result res ON res.race_id = pe.race_id AND res.lane = pe.lane
           WHERE pe.race_id=? ORDER BY pe.lane""", (race_id,))

    for b in boats:
        # コース別1着率(枠なりコース) = 1着数 / 進入回数 * 100
        ce, cf = b.get("course_entries"), b.get("course_firsts")
        b["course_first_rate"] = round(cf / ce * 100, 1) if ce and cf is not None else None
        # 全国3連対率 = (1着+2着+3着回数) / 出走回数 * 100（ファン手帳のコース別着回数から集計）
        agg = _rows(
            """SELECT SUM(COALESCE(firsts,0)+COALESCE(seconds,0)+COALESCE(thirds,0)) AS top3,
                      SUM(COALESCE(entries,0)) AS starts
               FROM racer_course_stats WHERE reg_no=?""", (b["reg_no"],))
        top3, starts = (agg[0]["top3"], agg[0]["starts"]) if agg else (None, None)
        b["nat_top3"] = round(top3 / starts * 100, 1) if starts else None
        # 展示タイム・進入: 直前情報(締切前の実測)を優先し、無ければ確定成績(K)にフォールバック。
        # 過去日・終了レースは直前情報を収集していない期間があり得るため、
        # レース確定後の公式データ(result)があればそちらで補完する。
        exhibition = b["ex_exhibition"] if b["ex_exhibition"] is not None else b["res_exhibition"]
        entry_course = b["ex_course"] or b["res_entry_course"] or b["lane"]
        b["exhibition"] = exhibition  # 後方互換(トップレベルにも保持)
        # 展示ST(ex_st)は直前情報の実測のみ。本番ST(res.start_timing)は結果情報のため
        # 「当日ST」欄には決して混入させない(過去レース検証時のリーク防止)。
        # モデルの主要入力（明示キー）
        b["features"] = {
            "tokuten_rate": b["nat_win"],          # 得点率(勝率) …学習は全国勝率
            "exhibition": exhibition,               # 当日展示タイム(直前→確定成績の順で補完)
            "motor_top2": b["motor_top2"],          # モーター2連率
            "nat_top3": b["nat_top3"],              # 全国3連対率(2〜3着予測で効く)
            "course_first_rate": b["course_first_rate"],  # コース別1着率(本物)
            "entry_course": entry_course,           # 進入(直前→確定成績→枠なりの順で補完)
        }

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
    }
