"""分析ページ（/lab）のAPI。data/lab.db（analysis/lab/build_lab.py が毎朝作り直す）を読むだけ。

GET /lab                  画面（frontend/lab.html）
GET /lab/api/meta         期間・場の一覧
GET /lab/api/course       コース別成績・決まり手・配当の概況
GET /lab/api/compare      条件ごとの比較（dim=venue|wind|wave|wdir|rno|rclass|grade|session|ym|c1ex|c1grade|nshift）
GET /lab/api/combos       出目ランキング（全部買った場合の回収率、前半/後半）と配当帯の分布
GET /lab/api/racer/search 選手検索 / GET /lab/api/racer/{reg_no} 選手の詳細
共通の絞り込み: period(last30|last90|last365|all) or from/to, jcd(カンマ区切り), grade, rclass, session,
                wind(0-2|3-4|5-6|7-), wave(0-2|3-5|6-9|10-), rno(例 1-4), nshift(0|1)
"""
from __future__ import annotations

import sqlite3
import time
from datetime import date as _date, timedelta
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter()
_ROOT = Path(__file__).resolve().parent.parent
_DB = _ROOT / "data" / "lab.db"
_NO_CACHE = {"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"}
_CACHE: dict[str, tuple[float, object]] = {}

WIND = "CASE WHEN wind IS NULL THEN '不明' WHEN wind<=2 THEN '0〜2m' WHEN wind<=4 THEN '3〜4m' WHEN wind<=6 THEN '5〜6m' ELSE '7m〜' END"
WAVE = "CASE WHEN wave IS NULL THEN '不明' WHEN wave<=2 THEN '0〜2cm' WHEN wave<=5 THEN '3〜5cm' WHEN wave<=9 THEN '6〜9cm' ELSE '10cm〜' END"
DIMS = {
    "venue": ("printf('%02d ',r.jcd)||v.name", "場"),
    "wind": (WIND.replace("wind", "r.wind"), "風速"),
    "wave": (WAVE.replace("wave", "r.wave"), "波高"),
    "wdir": ("coalesce(r.wdir,'不明')", "風向"),
    "rno": ("printf('%02dR',r.rno)", "レース番号"),
    "rclass": ("coalesce(r.rclass,'不明')", "種別"),
    "grade": ("coalesce(r.grade,'不明')", "グレード"),
    "session": ("coalesce(r.session,'不明')", "開催区分"),
    "ym": ("substr(r.d,1,7)", "月"),
    "c1ex": ("coalesce(r.c1_exrank||'位','不明')", "1コース艇の展示順位"),
    "c1grade": ("coalesce(r.c1_grade,'不明')", "1コース艇の級"),
    "nshift": ("CASE r.nshift WHEN 1 THEN '進入変更あり' ELSE '枠なり' END", "進入"),
}


def _conn():
    if not _DB.exists():
        raise HTTPException(503, "data/lab.db がありません（analysis/lab/run_build_lab.sh を実行）")
    c = sqlite3.connect(f"file:{_DB}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def _cached(key: str, fn):
    hit = _CACHE.get(key)
    mt = _DB.stat().st_mtime if _DB.exists() else 0
    if hit and hit[0] == mt:
        return hit[1]
    val = fn()
    if len(_CACHE) > 300:
        _CACHE.clear()
    _CACHE[key] = (mt, val)
    return val


def _where(c, p: dict, a: str = "r") -> tuple[str, list]:
    """共通の絞り込み → WHERE 句。a は races/entries どちらにもある列名で組む。"""
    w, args = [], []
    last = c.execute("SELECT v FROM meta WHERE k='last_date'").fetchone()[0]
    per = p.get("period") or "last365"
    if p.get("from"):
        w.append(f"{a}.d>=?"); args.append(p["from"])
    elif per != "all":
        days = {"last30": 30, "last90": 90, "last365": 365, "last730": 730}.get(per, 365)
        w.append(f"{a}.d>?"); args.append((_date.fromisoformat(last) - timedelta(days=days)).isoformat())
    if p.get("to"):
        w.append(f"{a}.d<=?"); args.append(p["to"])
    if p.get("jcd"):
        js = [int(x) for x in str(p["jcd"]).split(",") if x.strip().isdigit()]
        if js:
            w.append(f"{a}.jcd IN ({','.join('?' * len(js))})"); args += js
    for k in ("grade", "rclass", "session"):
        if p.get(k):
            w.append(f"{a}.{k}=?"); args.append(p[k])
    if p.get("wind"):
        w.append(f"({WIND.replace('wind', a + '.wind')})=?"); args.append({"0-2": "0〜2m", "3-4": "3〜4m", "5-6": "5〜6m", "7-": "7m〜"}.get(p["wind"], p["wind"]))
    if p.get("wave"):
        w.append(f"({WAVE.replace('wave', a + '.wave')})=?"); args.append({"0-2": "0〜2cm", "3-5": "3〜5cm", "6-9": "6〜9cm", "10-": "10cm〜"}.get(p["wave"], p["wave"]))
    if p.get("rno"):
        try:
            lo, hi = (int(x) for x in str(p["rno"]).split("-"))
            w.append(f"{a}.rno BETWEEN ? AND ?"); args += [lo, hi]
        except ValueError:
            pass
    if p.get("nshift") in ("0", "1"):
        w.append(f"{a}.nshift=?"); args.append(int(p["nshift"]))
    return (" AND ".join(w) or "1"), args


def _params(**kw) -> dict:
    return {k: v for k, v in kw.items() if v not in (None, "")}


@router.get("/lab")
def lab_page():
    return FileResponse(str(_ROOT / "frontend" / "lab.html"), media_type="text/html", headers=_NO_CACHE)


@router.get("/lab/api/meta")
def meta():
    c = _conn()
    try:
        m = {r["k"]: r["v"] for r in c.execute("SELECT k, v FROM meta")}
        m["venues"] = [dict(r) for r in c.execute("SELECT jcd, name FROM venue ORDER BY jcd")]
        m["grades"] = [r[0] for r in c.execute("SELECT DISTINCT grade FROM races WHERE grade IS NOT NULL ORDER BY 1")]
        m["rclasses"] = [r[0] for r in c.execute("SELECT DISTINCT rclass FROM races WHERE rclass IS NOT NULL ORDER BY 1")]
        m["sessions"] = [r[0] for r in c.execute("SELECT DISTINCT session FROM races WHERE session IS NOT NULL ORDER BY 1")]
        return m
    finally:
        c.close()


def _summary(c, w, args):
    s = c.execute(f"""SELECT count(*) n, sum(p3t IS NOT NULL) np, avg(win_course=1) c1win,
                       avg(win_course=1 AND kim='逃げ') nige, avg(p3t>=10000) manshu, avg(p3t<1000) kata,
                       avg(p3t) avg3t, avg(p2t) avg2t, avg(nshift) shift
                     FROM races r WHERE {w} AND win_lane IS NOT NULL""", args).fetchone()
    out = dict(s)
    vals = [r[0] for r in c.execute(f"SELECT p3t FROM races r WHERE {w} AND p3t IS NOT NULL ORDER BY p3t", args)]
    out["med3t"] = vals[len(vals) // 2] if vals else None
    return out


@router.get("/lab/api/course")
def course(period: str = "last365", jcd: str = "", grade: str = "", rclass: str = "", session: str = "", wind: str = "",
           wave: str = "", rno: str = "", nshift: str = ""):
    p = _params(period=period, jcd=jcd, grade=grade, rclass=rclass, session=session, wind=wind, wave=wave, rno=rno, nshift=nshift)

    def run():
        c = _conn()
        try:
            w, args = _where(c, p, "e")
            rows = [dict(r) for r in c.execute(f"""
                SELECT course, count(*) n, avg(rank=1) win, avg(rank BETWEEN 1 AND 2) top2, avg(rank BETWEEN 1 AND 3) top3,
                       avg(CASE WHEN st>0 THEN st END) st, avg(rank=0) out,
                       sum(kim='逃げ') k_nige, sum(kim='差し') k_sashi, sum(kim='まくり') k_makuri,
                       sum(kim='まくり差し') k_makurizashi, sum(kim='抜き') k_nuki, sum(kim='恵まれ') k_megumare
                FROM entries e WHERE {w} AND course BETWEEN 1 AND 6 GROUP BY course ORDER BY course""", args)]
            wr, ar = _where(c, p, "r")
            return {"courses": rows, "summary": _summary(c, wr, ar)}
        finally:
            c.close()
    return _cached("course" + repr(sorted(p.items())), run)


@router.get("/lab/api/compare")
def compare(dim: str = "venue", period: str = "last365", jcd: str = "", grade: str = "", rclass: str = "", session: str = "",
            wind: str = "", wave: str = "", rno: str = "", nshift: str = ""):
    if dim not in DIMS:
        raise HTTPException(400, "dim")
    p = _params(period=period, jcd=jcd, grade=grade, rclass=rclass, session=session, wind=wind, wave=wave, rno=rno, nshift=nshift)

    def run():
        c = _conn()
        try:
            w, args = _where(c, p, "r")
            expr, label = DIMS[dim]
            rows = [dict(r) for r in c.execute(f"""
                SELECT {expr} AS key, count(*) n,
                       avg(win_course=1) c1, avg(win_course=2) c2, avg(win_course=3) c3, avg(win_course=4) c4,
                       avg(win_course=5) c5, avg(win_course=6) c6, avg(win_course=1 AND kim='逃げ') nige,
                       avg(p3t>=10000) manshu, avg(p3t<1000) kata, avg(p3t) avg3t
                FROM races r JOIN venue v ON v.jcd=r.jcd
                WHERE {w} AND win_lane IS NOT NULL GROUP BY 1 ORDER BY 1""", args)]
            wr, ar = w, args
            return {"dim": dim, "label": label, "rows": rows, "summary": _summary(c, wr, ar)}
        finally:
            c.close()
    return _cached("cmp" + dim + repr(sorted(p.items())), run)


_BANDS = [(0, 1000, "〜999円"), (1000, 3000, "1,000〜2,999円"), (3000, 5000, "3,000〜4,999円"), (5000, 10000, "5,000〜9,999円"),
          (10000, 20000, "1万〜2万円"), (20000, 50000, "2万〜5万円"), (50000, 10**9, "5万円〜")]


@router.get("/lab/api/combos")
def combos(bet: str = "3t", period: str = "last365", jcd: str = "", grade: str = "", rclass: str = "", session: str = "",
           wind: str = "", wave: str = "", rno: str = "", nshift: str = "", top: int = 40):
    if bet not in ("3t", "2t"):
        raise HTTPException(400, "bet")
    p = _params(period=period, jcd=jcd, grade=grade, rclass=rclass, session=session, wind=wind, wave=wave, rno=rno, nshift=nshift)

    def run():
        c = _conn()
        try:
            w, args = _where(c, p, "r")
            rs = c.execute(f"SELECT d, combo3t, p3t, p2t FROM races r WHERE {w} AND combo3t IS NOT NULL ORDER BY d", args).fetchall()
            n = len(rs)
            if not n:
                return {"n": 0, "rows": [], "bands": []}
            mid = rs[n // 2]["d"]
            agg: dict[str, list] = {}
            n1 = sum(1 for r in rs if r["d"] < mid); n2 = n - n1
            for r in rs:
                if bet == "3t":
                    k, amt = r["combo3t"], r["p3t"]
                else:
                    k, amt = "-".join(r["combo3t"].split("-")[:2]), r["p2t"]
                if amt is None:
                    continue
                a = agg.setdefault(k, [0, 0, 0, 0, 0, 0])  # 回数, 払戻合計, 前半回数, 前半払戻, 後半回数, 後半払戻
                a[0] += 1; a[1] += amt
                if r["d"] < mid: a[2] += 1; a[3] += amt
                else: a[4] += 1; a[5] += amt
            rows = [{"combo": k, "hits": a[0], "rate": a[0] / n, "avg": a[1] / a[0], "roi": a[1] / (n * 100),
                     "roi1": a[3] / (n1 * 100) if n1 else None, "roi2": a[5] / (n2 * 100) if n2 else None}
                    for k, a in agg.items()]
            rows.sort(key=lambda x: -x["hits"])
            amts = [r["p3t"] for r in rs if r["p3t"]]
            bands = [{"band": lab, "n": sum(1 for x in amts if lo <= x < hi)} for lo, hi, lab in _BANDS]
            return {"n": n, "n1": n1, "n2": n2, "split": mid, "rows": rows[:max(10, min(top, 120))], "kinds": len(rows), "bands": bands}
        finally:
            c.close()
    return _cached("combo" + bet + str(top) + repr(sorted(p.items())), run)


@router.get("/lab/api/racer/search")
def racer_search(q: str):
    q = (q or "").replace(" ", "").replace("　", "")
    if not q:
        return []
    c = _conn()
    try:
        if q.isdigit():
            sql, a = "SELECT reg_no, name, last, n FROM racers WHERE reg_no=?", [int(q)]
        else:
            sql, a = "SELECT reg_no, name, last, n FROM racers WHERE name LIKE ? ORDER BY last DESC, n DESC LIMIT 30", [f"%{q}%"]
        return [dict(r) for r in c.execute(sql, a)]
    finally:
        c.close()


# コース別の決まり手（1着時）と負け方（負けた時の1着艇の決まり手）。jcd 指定で場別、空なら全国。2026-12-11
_KCOLS = """sum(e.kim='逃げ') k_nige, sum(e.kim='差し') k_sashi, sum(e.kim='まくり') k_makuri,
       sum(e.kim='まくり差し') k_makurizashi, sum(e.kim='抜き') k_nuki, sum(e.kim='恵まれ') k_megumare,
       sum(e.rank<>1 AND r.kim='逃げ') l_nige, sum(e.rank<>1 AND r.kim='差し') l_sashi, sum(e.rank<>1 AND r.kim='まくり') l_makuri,
       sum(e.rank<>1 AND r.kim='まくり差し') l_makurizashi, sum(e.rank<>1 AND r.kim='抜き') l_nuki, sum(e.rank<>1 AND r.kim='恵まれ') l_megumare"""


def _course_kim(c, w, args):
    return [dict(r) for r in c.execute(f"""
        SELECT e.course, count(*) n, avg(e.rank=1) win, avg(e.rank BETWEEN 1 AND 2) top2, avg(e.rank BETWEEN 1 AND 3) top3,
               avg(CASE WHEN e.st>0 THEN e.st END) st, {_KCOLS}
        FROM entries e JOIN races r ON r.race_id=e.race_id
        WHERE {w} AND e.course BETWEEN 1 AND 6 GROUP BY e.course ORDER BY e.course""", args)]


@router.get("/lab/api/racer/{reg_no}")
def racer(reg_no: int, period: str = "last365", jcd: str = ""):
    jcd = jcd if jcd.isdigit() else ""

    def avg_run():
        c = _conn()
        try:
            w, args = _where(c, {"period": period, "jcd": jcd}, "e")
            return _course_kim(c, w, args)
        finally:
            c.close()

    def run():
        c = _conn()
        try:
            wv, argsv = _where(c, {"period": period}, "e")
            wv += " AND e.reg_no=?"; argsv.append(reg_no)
            w, args = _where(c, {"period": period, "jcd": jcd}, "e")
            w += " AND e.reg_no=?"; args.append(reg_no)
            tot = dict(c.execute(f"""SELECT count(*) n, avg(rank=1) win, avg(rank BETWEEN 1 AND 2) top2, avg(rank BETWEEN 1 AND 3) top3,
                                 avg(CASE WHEN st>0 THEN st END) st, max(name) name, avg(rank=0) out
                                 FROM entries e WHERE {w}""", args).fetchone())
            by_course = _course_kim(c, w, args)
            by_venue = [dict(r) for r in c.execute(f"""
                SELECT v.name venue, e.jcd, count(*) n, avg(rank=1) win, avg(rank BETWEEN 1 AND 2) top2, avg(rank BETWEEN 1 AND 3) top3
                FROM entries e JOIN venue v ON v.jcd=e.jcd WHERE {wv} GROUP BY e.jcd ORDER BY n DESC""", argsv)]
            by_month = [dict(r) for r in c.execute(f"""
                SELECT substr(d,1,7) ym, count(*) n, avg(rank=1) win, avg(rank BETWEEN 1 AND 2) top2
                FROM entries e WHERE {w} GROUP BY 1 ORDER BY 1""", args)]
            recent = [dict(r) for r in c.execute("""
                SELECT e.d, v.name venue, e.rno, e.rclass, e.lane, e.course, e.rank, e.st, e.kim, e.ex_rank, e.motor2
                FROM entries e JOIN venue v ON v.jcd=e.jcd WHERE e.reg_no=? ORDER BY e.d DESC, e.rno DESC LIMIT 30""", (reg_no,))]
            prof = None
            try:
                s = sqlite3.connect(f"file:{_ROOT / 'suimen.db'}?mode=ro", uri=True, timeout=10)
                s.row_factory = sqlite3.Row
                r = s.execute("""SELECT reg_no, name, name_kana, branch, grade, age, height, weight, win_rate, top2_rate, avg_st,
                                        hometown, prev_grade, firsts, starts, champ_cnt, final_cnt, calc_from, calc_to
                                 FROM racer WHERE reg_no=?""", (reg_no,)).fetchone()
                prof = dict(r) if r else None
                s.close()
            except Exception:  # noqa: BLE001
                pass
            vname = c.execute("SELECT name FROM venue WHERE jcd=?", (int(jcd),)).fetchone()[0] if jcd else None
            return {"reg_no": reg_no, "jcd": int(jcd) if jcd else None, "venue": vname, "profile": prof, "total": tot,
                    "by_course": by_course, "by_venue": by_venue, "by_month": by_month, "recent": recent}
        finally:
            c.close()
    d = dict(_cached(f"racer{reg_no}{period}j{jcd}", run))
    d["avg_course"] = _cached(f"racer_avg{period}j{jcd}", avg_run)
    return d


# ---------- レースの解説・ポイント・展開予想（ルール型、2026-12-10） ----------
# 生成AIは使わず、場の傾向・気象・選手のコース別成績・展示から決まった型の文を作る。表示用（購入判断には使わない）。
_KN = {"k_nige": "逃げ", "k_sashi": "差し", "k_makuri": "まくり", "k_makurizashi": "まくり差し", "k_nuki": "抜き"}


def _st(x):
    if x is None:
        return None
    t = str(x).strip()
    if t.startswith("F") or t.startswith("L"):
        return None
    try:
        return float(t)
    except ValueError:
        return None


@router.get("/lab/api/preview/{race_id}")
def preview(race_id: int):
    def run():
        s = sqlite3.connect(f"file:{_ROOT / 'suimen.db'}?mode=ro", uri=True, timeout=10)
        s.row_factory = sqlite3.Row
        try:
            r = s.execute("""SELECT r.id, r.race_date, r.jcd, r.race_no, r.grade_class, v.name venue FROM race r
                             JOIN venue v ON v.jcd=r.jcd WHERE r.id=?""", (race_id,)).fetchone()
            if not r:
                raise HTTPException(404, "race")
            es = [dict(x) for x in s.execute("""SELECT pe.lane, pe.reg_no, pe.name, pe.grade, pe.nat_win, pe.motor_top2,
                        be.exhibition, be.ex_st, be.ex_course FROM program_entry pe
                        LEFT JOIN before_entry be ON be.race_id=pe.race_id AND be.lane=pe.lane
                        WHERE pe.race_id=? ORDER BY pe.lane""", (race_id,))]
            bi = s.execute("SELECT wind_speed_m, wind_dir, wave_cm FROM before_info WHERE race_id=? ORDER BY fetched_at DESC LIMIT 1",
                           (race_id,)).fetchone()
        finally:
            s.close()
        c = _conn()
        try:
            last = c.execute("SELECT v FROM meta WHERE k='last_date'").fetchone()[0]
            since = (_date.fromisoformat(last) - timedelta(days=365)).isoformat()
            since2 = (_date.fromisoformat(last) - timedelta(days=730)).isoformat()
            nat = {x["win_course"]: x["p"] for x in c.execute(
                "SELECT win_course, count(*)*1.0/(SELECT count(*) FROM races WHERE d>? AND win_course IS NOT NULL) p FROM races WHERE d>? AND win_course IS NOT NULL GROUP BY 1",
                (since, since))}
            vrow = c.execute("""SELECT count(*) n, avg(win_course=1) c1, avg(win_course=1 AND kim='逃げ') nige, avg(p3t>=10000) manshu,
                                avg(kim='まくり') makuri, avg(kim='差し') sashi, avg(kim='まくり差し') msashi
                                FROM races WHERE jcd=? AND d>? AND win_course IS NOT NULL""", (r["jcd"], since)).fetchone()
            wind = bi["wind_speed_m"] if bi else None
            wv = None
            if wind is not None:
                lo, hi = (0, 2) if wind <= 2 else (3, 4) if wind <= 4 else (5, 6) if wind <= 6 else (7, 99)
                wv = c.execute("""SELECT count(*) n, avg(win_course=1) c1 FROM races WHERE jcd=? AND d>? AND wind BETWEEN ? AND ?
                                  AND win_course IS NOT NULL""", (r["jcd"], since2, lo, hi)).fetchone()
            regs = [e["reg_no"] for e in es if e["reg_no"]]
            rc = {}
            if regs:
                for x in c.execute(f"""SELECT reg_no, course, count(*) n, avg(rank=1) win, avg(rank BETWEEN 1 AND 2) top2,
                        avg(CASE WHEN st>0 THEN st END) st, sum(kim='逃げ') k_nige, sum(kim='差し') k_sashi, sum(kim='まくり') k_makuri,
                        sum(kim='まくり差し') k_makurizashi, sum(kim='抜き') k_nuki
                        FROM entries WHERE reg_no IN ({','.join('?'*len(regs))}) AND d>? GROUP BY reg_no, course""", regs + [since2]):
                    rc[(x["reg_no"], x["course"])] = dict(x)
        finally:
            c.close()

        # ---- 艇ごとの材料 ----
        post = any(e["exhibition"] for e in es)
        exs = sorted(e["exhibition"] for e in es if e["exhibition"])
        for e in es:
            e["course"] = e["ex_course"] or e["lane"]
            e["exr"] = exs.index(e["exhibition"]) + 1 if e["exhibition"] else None
            e["st"] = _st(e["ex_st"])
            e["cs"] = rc.get((e["reg_no"], e["course"]))
        byc = {e["course"]: e for e in es}
        sts = [e["st"] for e in es if e["st"] is not None]
        mot = max((e["motor_top2"] or 0) for e in es) if es else 0
        pct = lambda v: f"{v*100:.0f}%"  # noqa: E731

        # ---- 解説 ----
        lines = []
        if vrow and vrow["n"]:
            d1 = vrow["c1"] - (nat.get(1) or 0)
            tone = "イン有利の水面" if d1 >= 0.03 else "インが弱めの水面" if d1 <= -0.03 else "全国並みのイン水面"
            lines.append(f"{r['venue']}は直近1年の1コース1着率{pct(vrow['c1'])}（全国{pct(nat.get(1) or 0)}）で{tone}。万舟率は{pct(vrow['manshu'])}。")
        if bi:
            t = f"風{bi['wind_dir'] or ''}{bi['wind_speed_m']}m・波{bi['wave_cm']}cm"
            if wv and wv["n"] >= 80 and vrow and vrow["n"]:
                t += f"。この場でこの風速帯のときの1コース1着率は{pct(wv['c1'])}（{wv['n']}R）"
            lines.append(t + "。")
        if any(e["ex_course"] and e["ex_course"] != e["lane"] for e in es):
            mv = "、".join(f"{e['lane']}号艇→{e['ex_course']}コース" for e in sorted(es, key=lambda x: x["course"]) if e["ex_course"] and e["ex_course"] != e["lane"])
            lines.append(f"展示で進入が動いた（{mv}）。本番も同じとは限らない。")
        if not post:
            lines.append("展示前のため、展示タイム・STはまだ反映していない。")

        # ---- ポイント ----
        pts = []
        e1 = byc.get(1)
        if e1:
            cs = e1["cs"]
            t = f"1コースは{e1['lane']}号艇 {e1['name']}（{e1['grade'] or ''}）"
            if cs and cs["n"] >= 5:
                t += f"。1コースの1着率{pct(cs['win'])}（直近2年{cs['n']}走）"
            if e1["exr"]:
                t += f"、展示{e1['exr']}位"
            if e1["st"] is not None:
                t += f"、展示ST{e1['st']:.2f}"
            pts.append(t + "。")
        top_ex = next((e for e in es if e["exr"] == 1), None)
        if top_ex and top_ex["course"] != 1:
            pts.append(f"展示タイム1位は{top_ex['course']}コースの{top_ex['name']}（{top_ex['exhibition']:.2f}）。足は良さそう。")
        if sts and e1 and e1["st"] is not None:
            fast = [e for e in es if e["st"] is not None and e["course"] in (2, 3, 4) and e["st"] <= e1["st"] - 0.05]
            for e in fast[:2]:
                pts.append(f"{e['course']}コース {e['name']}の展示STが{e['st']:.2f}と1コースより速い。攻める形になりやすい。")
        if mot:
            em = max(es, key=lambda x: x["motor_top2"] or 0)
            if em["motor_top2"] and em["motor_top2"] >= 40:
                pts.append(f"モーター2連率トップは{em['lane']}号艇（{em['motor_top2']:.1f}%）。")
        outs = [e for e in es if e["course"] >= 4 and e["grade"] == "A1"]
        for e in outs[:1]:
            pts.append(f"{e['course']}コースにA1の{e['name']}。外からでも上位に絡む力がある。")
        weak = [e for e in es if e["course"] <= 3 and e["grade"] in ("B1", "B2")]
        for e in weak[:1]:
            if e["course"] == 1:
                pts.append(f"1コースが{e['grade']}級。インが崩れる余地あり。")

        # ---- 展開予想 ----
        sc = []
        if e1:
            cs1 = e1["cs"]
            base = (cs1["win"] if cs1 and cs1["n"] >= 8 else None)
            v1 = vrow["c1"] if vrow and vrow["n"] else (nat.get(1) or 0.55)
            score = (base if base is not None else v1) * 0.7 + v1 * 0.3
            if e1["exr"] and e1["exr"] <= 2: score += 0.05
            if e1["exr"] and e1["exr"] >= 5: score -= 0.07
            if e1["grade"] in ("B1", "B2"): score -= 0.08
            attackers = [e for e in es if e["course"] in (2, 3, 4)]

            def atk(e):
                cs = e["cs"] or {}
                st_adv = (e1["st"] - e["st"]) if (e["st"] is not None and e1["st"] is not None) else 0
                return (cs.get("win") or 0) + st_adv * 2 + (0.03 if e["exr"] == 1 else 0)
            a = max(attackers, key=atk) if attackers else None
            def style(e):
                cs = e["cs"] or {}
                ks = {k: cs.get(k) or 0 for k in _KN if k != "k_nige"}
                if not sum(ks.values()):
                    return {2: "差し", 3: "まくり差し", 4: "まくり"}.get(e["course"], "差し")
                return _KN[max(ks, key=ks.get)]
            if score >= 0.6:
                sc.append(f"本線は1コース{e1['name']}の逃げ。")
                if a:
                    sc.append(f"相手筆頭は{a['course']}コース{a['name']}（得意は{style(a)}）。")
            elif score >= 0.45:
                sc.append(f"1コース{e1['name']}の逃げが中心だが、盤石ではない。")
                if a:
                    sc.append(f"{a['course']}コース{a['name']}の{style(a)}が届く展開も十分。")
            else:
                sc.append(f"1コース{e1['name']}は信頼しきれない。")
                if a:
                    sc.append(f"{a['course']}コース{a['name']}の{style(a)}を中心に、波乱含み。")
            sc_score = round(score, 3)
        else:
            sc_score = None
        # 2026-12-14 UI第3段階: 進入コース別の自前成績（lab.db、直近2年）と場の決まり手を画面の表にも出す
        boats = [{"lane": e["lane"], "course": e["course"],
                  "cs": ({k: (round(v, 4) if isinstance(v, float) else v) for k, v in e["cs"].items() if k != "reg_no"}
                         if e["cs"] else None)} for e in es]
        venue = ({k: (round(vrow[k], 4) if isinstance(vrow[k], float) else vrow[k]) for k in vrow.keys()}
                 if vrow and vrow["n"] else None)
        return {"race_id": race_id, "post": post, "summary": lines, "points": pts, "scenario": sc, "in_score": sc_score,
                "boats": boats, "venue": venue, "as_of": last, "since2": since2}
    return _cached(f"preview{race_id}:{int(time.time() // 120)}", run)  # 展示・気象が入るので2分ごとに作り直す


@router.get("/lab/api/second")
def second(jcd: int):
    """この場の直近1年（全国も）で、1着のコースごとの2着コースの割合。/pc の「2着候補」用。2026-12-11"""
    def run():
        c = _conn()
        try:
            last = c.execute("SELECT v FROM meta WHERE k='last_date'").fetchone()[0]
            since = (_date.fromisoformat(last) - timedelta(days=365)).isoformat()
            out = {}
            for scope, cond, args in (("venue", "AND a.jcd=?", [jcd]), ("all", "", [])):
                rows = c.execute(f"""SELECT a.course c1, b.course c2, count(*) n FROM entries a
                        JOIN entries b ON b.race_id=a.race_id AND b.rank=2
                        WHERE a.rank=1 AND a.d>? {cond} AND a.course BETWEEN 1 AND 6 AND b.course BETWEEN 1 AND 6
                        GROUP BY 1,2""", [since] + args).fetchall()
                d = {}
                for r in rows:
                    d.setdefault(r["c1"], {})[r["c2"]] = r["n"]
                out[scope] = {str(k): {"n": sum(v.values()), "rate": {str(j): round(m / sum(v.values()), 4) for j, m in v.items()}}
                              for k, v in d.items()}
            return {"jcd": jcd, "since": since, "last": last, **out}
        finally:
            c.close()
    return _cached(f"second{jcd}", run)


def _warmup():
    """起動直後に、最初に開かれる既定条件の集計を作っておく（初回の待ち時間を減らす）。"""
    try:
        course(); compare(dim="venue"); combos()
    except Exception:  # noqa: BLE001
        pass


import threading as _threading  # noqa: E402
_threading.Thread(target=_warmup, daemon=True).start()
