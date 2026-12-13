"""公式レース結果ページ(owpc/pc/race/raceresult)のパーサと保存。2026-12-10 追加。

目的: 競走成績ファイル(K)は10分ごとの取込なので、着順・払戻が画面に出るまで最大15分ほどかかる。
締切後にレースごとの結果ページを読み、result / payout に先に入れておく。
- 保存は「無ければ入れる」だけ(ON CONFLICT DO NOTHING)。あとでKを取り込むと K の値で上書きされる(K側は DO UPDATE)。
- 形式は K に合わせる: rank '01'〜'06'(失格等は半角の記号), race_time '1.46.8', 名前は空白なし,
  払戻は K と同じ4券種(3t/3f/2t/2f)、組番はハイフン区切り。
"""
from __future__ import annotations

import re
import unicodedata

from bs4 import BeautifulSoup

BET_MAP = {"3連単": "3t", "3連複": "3f", "2連単": "2t", "2連複": "2f"}


def _txt(el) -> str:
    return unicodedata.normalize("NFKC", el.get_text(" ", strip=True)) if el else ""


def _rank(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).strip()
    return f"{int(s):02d}" if s.isdigit() else s


def _race_time(s: str) -> str | None:
    m = re.match(r"(\d+)'(\d+)\"(\d+)", unicodedata.normalize("NFKC", s).strip())
    return f"{m.group(1)}.{m.group(2)}.{m.group(3)}" if m else None


def parse_result(html: str) -> dict | None:
    """結果が未掲載なら None。掲載済みなら {'rows': [...], 'payouts': {bt: (combo, amount)}, 'kimarite': str}"""
    if "データはありません" in html:
        return None
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    tbl = None
    for t in soup.select("table"):
        ths = [_txt(th) for th in t.select("thead th")]
        if ths[:2] == ["着", "枠"]:
            tbl = t
            break
    if tbl is None:
        return None
    for tr in tbl.select("tbody tr"):
        tds = tr.find_all("td")
        if len(tds) < 4:
            continue
        lane = _txt(tds[1])
        if not lane.isdigit():
            continue
        spans = tds[2].find_all("span")
        reg = _txt(spans[0]) if spans else ""
        name = re.sub(r"\s+", "", _txt(spans[1])) if len(spans) > 1 else None
        rows.append({"lane": int(lane), "rank": _rank(_txt(tds[0])),
                     "reg_no": int(reg) if reg.isdigit() else None, "name": name,
                     "race_time": _race_time(_txt(tds[3]))})
    if not rows:
        return None
    # スタート情報: 上から進入コース順。艇番と ST（".08" / "F.01" など）、1着艇の行に決まり手
    st_by_lane, course_by_lane = {}, {}
    for course, div in enumerate(soup.select("div.table1_boatImage1"), 1):
        num = div.select_one(".table1_boatImage1Number")
        tm = div.select_one(".table1_boatImage1TimeInner")
        if not num or not num.get_text(strip=True).isdigit():
            continue
        lane = int(num.get_text(strip=True))
        course_by_lane[lane] = course
        if tm:
            tok = unicodedata.normalize("NFKC", tm.get_text(" ", strip=True)).split()
            if tok:
                v = tok[0]
                st_by_lane[lane] = ("0" + v) if v.startswith(".") else v
    for r in rows:
        r["entry_course"] = course_by_lane.get(r["lane"])
        r["start_timing"] = st_by_lane.get(r["lane"])
    kimarite = None
    for t in soup.select("table"):
        if [_txt(th) for th in t.select("thead th")] == ["決まり手"]:
            td = t.select_one("tbody td")
            kimarite = _txt(td) or None
    payouts = {}
    for t in soup.select("table"):
        if [_txt(th) for th in t.select("thead th")][:3] != ["勝式", "組番", "払戻金"]:
            continue
        for tb in t.select("tbody"):
            tr = tb.select_one("tr")
            if not tr:
                continue
            tds = tr.find_all("td")
            if len(tds) < 3:
                continue
            bt = BET_MAP.get(_txt(tds[0]))
            if not bt:
                continue
            nums = [n.get_text(strip=True) for n in tds[1].select(".numberSet1_number")]
            amt = re.sub(r"[^\d]", "", _txt(tds[2]))
            if nums and amt:
                payouts[bt] = ("-".join(nums), int(amt))
    return {"rows": rows, "payouts": payouts, "kimarite": kimarite}


def store_result(conn, race_id: int, res: dict) -> int:
    """result / payout に「無ければ入れる」。戻り値=入れた着順行数。K取込時に上書きされる。"""
    n = 0
    for r in res["rows"]:
        cur = conn.execute(
            """INSERT INTO result(race_id,lane,rank,reg_no,name,entry_course,start_timing,race_time,kimarite)
               VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(race_id,lane) DO NOTHING""",
            (race_id, r["lane"], r["rank"], r["reg_no"], r["name"], r["entry_course"],
             r["start_timing"], r["race_time"], res["kimarite"] if r["rank"] == "01" else None))
        n += cur.rowcount or 0
    for bt, (combo, amount) in res["payouts"].items():
        conn.execute(
            """INSERT INTO payout(race_id,bet_type,combo,amount) VALUES(?,?,?,?)
               ON CONFLICT(race_id,bet_type) DO NOTHING""", (race_id, bt, combo, amount))
    conn.commit()
    return n
