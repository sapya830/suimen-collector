"""リアルタイム層：オッズ・直前情報のスクレイピング。

公式のLZH(番組表B/成績K)には締切前オッズが含まれないため、
締切まで刻々更新されるオッズは公式レースページから取得し odds_ts に時系列で蓄積する。

礼儀: POLITE_INTERVAL_SEC 以上の間隔・User-Agent明示。robots.txt/利用規約を必ず確認のこと。
"""
from __future__ import annotations

import time
import urllib.request
from datetime import datetime, timezone

from bs4 import BeautifulSoup

from .config import (
    USER_AGENT, POLITE_INTERVAL_SEC,
    ODDS2TF_URL, ODDS3T_URL, ODDS3F_URL, ODDSK_URL, ODDSTF_URL, BEFORE_URL,
)
from .parse_before import parse_before

_last_fetch = 0.0

# HTMLパーサ: lxml があれば使う（html.parser より高速）。無ければ標準にフォールバック。
try:
    import lxml  # noqa: F401
    _PARSER = "lxml"
except ImportError:
    _PARSER = "html.parser"

# lxmlがXML的な断片をHTMLとして解析する際の警告は実害がないため抑制（ログ汚れ防止）。
try:
    import warnings
    from bs4 import XMLParsedAsHTMLWarning
    warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)
except Exception:
    pass


def _polite_get(url: str, timeout: int = 30) -> str:
    """最小間隔を守って取得。"""
    global _last_fetch
    wait = POLITE_INTERVAL_SEC - (time.monotonic() - _last_fetch)
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        html = r.read().decode("utf-8", "replace")
    _last_fetch = time.monotonic()
    return html


def _odds_tables(html: str):
    soup = BeautifulSoup(html, _PARSER)
    return [t for t in soup.select("table") if t.select("td.oddsPoint")]


def _row_pairs(row):
    """1行を (艇番td群, oddsPoint) の順で走査しやすい形に。"""
    boat, out = None, []
    for c in row.find_all("td"):
        cls = c.get("class") or []
        if any(x.startswith("is-boatColor") for x in cls):
            boat = c.get_text(strip=True)
        elif "oddsPoint" in cls:
            out.append((boat, c.get_text(strip=True)))
    return out


def parse_2t(html: str) -> dict[str, str]:
    """2連単: 列=1着, セル内艇番=2着。30通り。"""
    tbls = _odds_tables(html)
    if not tbls:
        return {}
    out: dict[str, str] = {}
    for row in tbls[0].select("tr"):
        for col, (b2, od) in enumerate(_row_pairs(row)):
            if b2:
                out[f"{col + 1}-{b2}"] = od
    return out


def parse_3t(html: str) -> dict[str, str]:
    """3連単: 列=1着, rowspanの艇番=2着, 各行の艇番=3着。120通り。"""
    tbls = [t for t in _odds_tables(html) if len(t.select("td.oddsPoint")) >= 100]
    if not tbls:
        return {}
    table = tbls[0]
    combos: dict[str, str] = {}
    active: dict[int, list] = {}  # col -> [remaining, second]
    for row in table.select("tr"):
        if not row.select("td.oddsPoint"):
            continue
        tds = row.find_all("td")
        p, col = 0, 0
        while p < len(tds) and col < 6:
            if active.get(col, [0, None])[0] > 0:
                second = active[col][1]
            else:
                cell = tds[p]
                cls = cell.get("class") or []
                if any(x.startswith("is-boatColor") for x in cls):
                    second = cell.get_text(strip=True)
                    active[col] = [int(cell.get("rowspan", 1)), second]
                    p += 1
                else:
                    second = None
            third_cell = tds[p]; p += 1
            tcls = third_cell.get("class") or []
            third = third_cell.get_text(strip=True) if any(
                x.startswith("is-boatColor") for x in tcls) else None
            odds = tds[p].get_text(strip=True); p += 1
            if second and third:
                combos[f"{col + 1}-{second}-{third}"] = odds
            if col in active:
                active[col][0] -= 1
            col += 1
    return combos


def _canon(*boats) -> str:
    """組番を昇順に正規化（連複系の重複防止）。"""
    return "-".join(str(b) for b in sorted(int(x) for x in boats))


def _triangular_pairs(row):
    """列=1艇目, セル内艇番=2艇目 の三角表を (col, boat, odds) で返す。"""
    out, col, boat = [], 0, None
    for c in row.find_all("td"):
        cls = c.get("class") or []
        if "is-disabled" in cls:
            continue
        if any(x.startswith("is-boatColor") for x in cls):
            boat = c.get_text(strip=True)
        elif "oddsPoint" in cls:
            out.append((col, boat, c.get_text(strip=True)))
            col += 1
            boat = None
    return out


def parse_2f(html: str) -> dict[str, str]:
    """2連複: 2連単/2連複ページの2番目のオッズ表。15通り（i<j）。"""
    tbls = _odds_tables(html)
    if len(tbls) < 2:
        return {}
    out: dict[str, str] = {}
    for row in tbls[1].select("tr"):
        for col, b2, od in _triangular_pairs(row):
            if b2:
                out[_canon(col + 1, b2)] = od
    return out


def parse_kaku(html: str) -> dict[str, str]:
    """拡連複: 列=1艇目, セル内艇番=2艇目。15通り（i<j）。オッズは範囲 'min-max'。"""
    tbls = _odds_tables(html)
    if not tbls:
        return {}
    out: dict[str, str] = {}
    for row in tbls[0].select("tr"):
        for col, b2, od in _triangular_pairs(row):
            if b2:
                out[_canon(col + 1, b2)] = od
    return out


def parse_3f(html: str) -> dict[str, str]:
    """3連複: 列=1艇目, rowspan艇番=2艇目, 各行艇番=3艇目。20通り（i<j<k）。"""
    tbls = [t for t in _odds_tables(html) if len(t.select("td.oddsPoint")) >= 15]
    if not tbls:
        return {}
    table = tbls[0]
    combos: dict[str, str] = {}
    active: dict[int, list] = {}  # col -> [remaining, second]
    for row in table.select("tr"):
        if not row.select("td.oddsPoint"):
            continue
        tds = [c for c in row.find_all("td") if "is-disabled" not in (c.get("class") or [])]
        p, col = 0, 0
        while p < len(tds):
            if active.get(col, [0, None])[0] > 0:
                second = active[col][1]
            else:
                cell = tds[p]
                cls = cell.get("class") or []
                if any(x.startswith("is-boatColor") for x in cls):
                    second = cell.get_text(strip=True)
                    active[col] = [int(cell.get("rowspan", 1)), second]
                    p += 1
                else:
                    second = None
            if p >= len(tds):
                break
            third_cell = tds[p]; p += 1
            tcls = third_cell.get("class") or []
            third = third_cell.get_text(strip=True) if any(
                x.startswith("is-boatColor") for x in tcls) else None
            if p >= len(tds):
                break
            odds = tds[p].get_text(strip=True); p += 1
            if second and third:
                combos[_canon(col + 1, second, third)] = odds
            if col in active:
                active[col][0] -= 1
            col += 1
    return combos


def _single_odds(html: str, table_idx: int) -> dict[str, str]:
    """単勝/複勝: 艇番td + oddsPoint の素直な表。"""
    tbls = _odds_tables(html)
    if len(tbls) <= table_idx:
        return {}
    out: dict[str, str] = {}
    for row in tbls[table_idx].select("tr"):
        boat = row.select_one("[class*=is-boatColor]")
        od = row.select_one("td.oddsPoint")
        if boat and od:
            out[boat.get_text(strip=True)] = od.get_text(strip=True)
    return out


def parse_win(html: str) -> dict[str, str]:
    """単勝: 6通り。"""
    return _single_odds(html, 0)


def parse_place(html: str) -> dict[str, str]:
    """複勝: 6通り。オッズは範囲 'min-max'。"""
    return _single_odds(html, 1)


# bet_type -> (URL, パーサ)。同一ページ共有のものは同じURLになる。
FETCHERS = {
    "3t": (ODDS3T_URL, parse_3t),
    "3f": (ODDS3F_URL, parse_3f),
    "2t": (ODDS2TF_URL, parse_2t),
    "2f": (ODDS2TF_URL, parse_2f),
    "k":  (ODDSK_URL, parse_kaku),    # 拡連複
    "win":   (ODDSTF_URL, parse_win),
    "place": (ODDSTF_URL, parse_place),
}
# 既定で収集する券種
DEFAULT_BET_TYPES = ("3t", "3f", "2t", "2f", "k", "win", "place")


def fetch_odds(bet_type: str, jcd: int, rno: int, hd: str) -> dict[str, str]:
    """指定券種のオッズを取得。hd=YYYYMMDD。組番→オッズ文字列。"""
    url_tmpl, parser = FETCHERS[bet_type]
    html = _polite_get(url_tmpl.format(rno=rno, jcd=f"{jcd:02d}", hd=hd))
    return parser(html)


def fetch_odds_grouped(bet_types, jcd: int, rno: int, hd: str) -> dict[str, dict]:
    """ページ単位で1回だけ取得し、同一ページの複数券種をまとめてパース。"""
    by_url: dict[str, list] = {}
    for bt in bet_types:
        url = FETCHERS[bt][0].format(rno=rno, jcd=f"{jcd:02d}", hd=hd)
        by_url.setdefault(url, []).append(bt)
    result: dict[str, dict] = {}
    for url, bts in by_url.items():
        html = _polite_get(url)
        for bt in bts:
            result[bt] = FETCHERS[bt][1](html)
    return result


def _odds_value(val: str):
    """オッズ文字列を数値化。範囲 'min-max'(拡連複/複勝)は下限を採用。"""
    if val is None:
        return None
    val = val.strip()
    if "-" in val:  # 'min-max'
        val = val.split("-", 1)[0].strip()
    try:
        return float(val)
    except ValueError:
        return None  # 欠場/締切後の '欠' 等


def store_odds(conn, race_id: int, bet_type: str, odds: dict[str, str]) -> int:
    """オッズを odds_ts に1スナップショットとして追記。戻り値=件数。"""
    now = datetime.now(timezone.utc).isoformat()
    rows = [(race_id, bet_type, combo, _odds_value(val), now)
            for combo, val in odds.items()]
    conn.executemany(
        "INSERT INTO odds_ts(race_id,bet_type,combo,odds,fetched_at) VALUES(?,?,?,?,?)",
        rows,
    )
    conn.commit()
    return len(rows)


def snapshot_race(conn, race_id: int, jcd: int, rno: int, hd: str,
                  bet_types=DEFAULT_BET_TYPES) -> dict[str, int]:
    """1レースについて指定券種のオッズを取得・保存（ページは重複取得しない）。"""
    grouped = fetch_odds_grouped(bet_types, jcd, rno, hd)
    return {bt: store_odds(conn, race_id, bt, odds) for bt, odds in grouped.items()}


def fetch_before(jcd: int, rno: int, hd: str):
    """直前情報を取得しパースして返す（BeforeInfo）。"""
    html = _polite_get(BEFORE_URL.format(rno=rno, jcd=f"{jcd:02d}", hd=hd))
    return parse_before(html)


def store_before(conn, race_id: int, info) -> int:
    """直前情報を before_info/before_entry に upsert（最新を保持）。戻り値=艇数。"""
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """INSERT INTO before_info
           (race_id,temp_c,weather,wind_speed_m,wind_dir_code,wind_dir,
            water_temp_c,wave_cm,fetched_at)
           VALUES(?,?,?,?,?,?,?,?,?)
           ON CONFLICT(race_id) DO UPDATE SET
            temp_c=excluded.temp_c,weather=excluded.weather,
            wind_speed_m=excluded.wind_speed_m,wind_dir_code=excluded.wind_dir_code,
            wind_dir=excluded.wind_dir,water_temp_c=excluded.water_temp_c,
            wave_cm=excluded.wave_cm,fetched_at=excluded.fetched_at""",
        (race_id, info.temp_c, info.weather, info.wind_speed_m, info.wind_dir_code,
         info.wind_dir, info.water_temp_c, info.wave_cm, now),
    )
    for e in info.entries:
        conn.execute(
            """INSERT INTO before_entry
               (race_id,lane,name,exhibition,tilt,weight_kg,ex_course,ex_st)
               VALUES(?,?,?,?,?,?,?,?)
               ON CONFLICT(race_id,lane) DO UPDATE SET
                name=excluded.name,exhibition=excluded.exhibition,tilt=excluded.tilt,
                weight_kg=excluded.weight_kg,ex_course=excluded.ex_course,
                ex_st=excluded.ex_st""",
            (race_id, e.lane, e.name, e.exhibition, e.tilt, e.weight_kg,
             e.ex_course, e.ex_st),
        )
    conn.commit()
    return len(info.entries)


def snapshot_before(conn, race_id: int, jcd: int, rno: int, hd: str) -> int:
    """直前情報を取得・保存。戻り値=展示タイムが入っている艇数。

    0 が返る場合は「ページはあるが展示未発表(展示航走前)」を意味するので、
    呼び出し側は完了扱いにせず後で再試行すべき。
    """
    info = fetch_before(jcd, rno, hd)
    store_before(conn, race_id, info)
    return sum(1 for e in info.entries if e.exhibition is not None)
