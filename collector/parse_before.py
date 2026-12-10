"""直前情報(beforeinfo)パーサ。

締切前に確定する情報を先行取得する:
  - 各艇: 展示タイム / チルト / 調整重量 / 選手名
  - スタート展示: 進入コース(隊形) と 展示ST
  - 水面気象: 気温 / 天候 / 風速 / 風向(コード) / 水温 / 波高

公式ページ owpc/pc/race/beforeinfo のHTML構造:
  展示テーブル  : table.is-w748 の tbody(艇ごと)
  スタート展示  : div.table1_boatImage1 の並び順 = 進入コース(1..6)
  気象          : .weather1 の .weather1_bodyUnit(クラスで種別判定)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict

from bs4 import BeautifulSoup

from .util import to_float, to_int, clean_name

# lxml があれば高速パーサを使う（無ければ標準へフォールバック）
try:
    import lxml  # noqa: F401
    _PARSER = "lxml"
except ImportError:
    _PARSER = "html.parser"

# 風向コード(is-windN) → 概略方位。公式の矢印表現に対応。
# 厳密な方位定義は運用側で検証・調整可能なように別マップで持つ。
WIND_DIR = {
    1: "北", 2: "北北東", 3: "北東", 4: "東北東", 5: "東", 6: "東南東",
    7: "南東", 8: "南南東", 9: "南", 10: "南南西", 11: "南西", 12: "西南西",
    13: "西", 14: "西北西", 15: "北西", 16: "北北西",
}


@dataclass
class BeforeEntry:
    lane: int
    name: str | None
    exhibition: float | None   # 展示タイム
    tilt: float | None         # チルト
    weight_kg: float | None    # 調整重量
    ex_course: int | None      # 展示進入コース
    ex_st: str | None          # 展示ST(F/Lはそのまま)


@dataclass
class BeforeInfo:
    temp_c: float | None
    weather: str | None
    wind_speed_m: int | None
    wind_dir_code: int | None
    wind_dir: str | None
    water_temp_c: float | None
    wave_cm: int | None
    entries: list[BeforeEntry] = field(default_factory=list)


def _num(text: str | None):
    if not text:
        return None
    m = re.search(r"-?\d+(?:\.\d+)?", text)
    return float(m.group()) if m else None


def _parse_weather(soup) -> dict:
    w = soup.select_one(".weather1")
    out = dict(temp_c=None, weather=None, wind_speed_m=None,
               wind_dir_code=None, water_temp_c=None, wave_cm=None)
    if not w:
        return out
    for u in w.select(".weather1_bodyUnit"):
        cls = u.get("class") or []
        label = u.select_one(".weather1_bodyUnitLabelTitle")
        data = u.select_one(".weather1_bodyUnitLabelData")
        ltxt = label.get_text(strip=True) if label else ""
        dtxt = data.get_text(strip=True) if data else ""
        if "is-direction" in cls:            # 気温
            out["temp_c"] = _num(dtxt)
        elif "is-weather" in cls:            # 天候(ラベル側)
            out["weather"] = ltxt or None
        elif "is-wind" in cls and "is-windDirection" not in cls:  # 風速
            out["wind_speed_m"] = to_int(re.sub(r"[^\d]", "", dtxt) or None)
        elif "is-windDirection" in cls:      # 風向(is-windN クラス)
            img = u.select_one("[class*=is-wind]")
            if img:
                m = re.search(r"is-wind(\d+)", " ".join(img.get("class") or []))
                if m:
                    out["wind_dir_code"] = int(m.group(1))
        elif "is-waterTemperature" in cls:   # 水温
            out["water_temp_c"] = _num(dtxt)
        elif "is-wave" in cls:               # 波高
            out["wave_cm"] = to_int(re.sub(r"[^\d]", "", dtxt) or None)
    return out


def _parse_exhibition(soup) -> dict[int, dict]:
    """艇番 -> {name, exhibition, tilt, weight}。

    各tbody先頭trの列順: [艇番][写真][選手名][調整重量kg][展示T][チルト]...
    調整重量(末尾kg)セルを起点に、その直後=展示タイム、次=チルトを取る。
    """
    out: dict[int, dict] = {}
    target = None
    for t in soup.select("table"):
        cls = t.get("class") or []
        if "is-w748" in cls and len(t.select("tbody")) >= 6:
            target = t
            break
    if target is None:
        return out
    for tb in target.select("tbody"):
        head = tb.select_one("tr")
        if not head:
            continue
        tds = head.find_all("td")
        lane_td = tb.select_one("[class*=is-boatColor]")
        lane = to_int(lane_td.get_text(strip=True)) if lane_td else None
        if lane is None:
            continue
        texts = [c.get_text(strip=True) for c in tds]
        name_td = head.select_one(".is-fs18, .is-fBold")
        name = name_td.get_text(strip=True) if name_td else None
        widx = next((i for i, t in enumerate(texts) if t.endswith("kg")), None)
        weight = _num(texts[widx]) if widx is not None else None
        exhibition = _num(texts[widx + 1]) if widx is not None and widx + 1 < len(texts) else None
        tilt = _num(texts[widx + 2]) if widx is not None and widx + 2 < len(texts) else None
        out[lane] = dict(name=clean_name(name) if name else None,
                         exhibition=exhibition, tilt=tilt, weight_kg=weight)
    return out


def _parse_start_exhibition(soup) -> dict[int, dict]:
    """艇番 -> {ex_course, ex_st}。div.table1_boatImage1 の並び順=進入コース。"""
    out: dict[int, dict] = {}
    for course, div in enumerate(soup.select(".table1_boatImage1"), start=1):
        num = div.select_one(".table1_boatImage1Number")
        tm = div.select_one(".table1_boatImage1Time")
        lane = to_int(num.get_text(strip=True)) if num else None
        if lane is None:
            continue
        st = tm.get_text(strip=True) if tm else None
        out[lane] = dict(ex_course=course, ex_st=st or None)
    return out


def parse_before(html: str) -> BeforeInfo:
    soup = BeautifulSoup(html, _PARSER)
    wx = _parse_weather(soup)
    ex = _parse_exhibition(soup)
    se = _parse_start_exhibition(soup)
    info = BeforeInfo(
        temp_c=wx["temp_c"], weather=wx["weather"],
        wind_speed_m=wx["wind_speed_m"], wind_dir_code=wx["wind_dir_code"],
        wind_dir=WIND_DIR.get(wx["wind_dir_code"]),
        water_temp_c=wx["water_temp_c"], wave_cm=wx["wave_cm"],
    )
    for lane in sorted(set(ex) | set(se)):
        e = ex.get(lane, {})
        s = se.get(lane, {})
        info.entries.append(BeforeEntry(
            lane=lane, name=e.get("name"), exhibition=e.get("exhibition"),
            tilt=e.get("tilt"), weight_kg=e.get("weight_kg"),
            ex_course=s.get("ex_course"), ex_st=s.get("ex_st"),
        ))
    return info


if __name__ == "__main__":
    import sys, json, urllib.request
    from .config import BEFORE_URL, USER_AGENT
    jcd, rno, hd = sys.argv[1], sys.argv[2], sys.argv[3]
    url = BEFORE_URL.format(rno=rno, jcd=f"{int(jcd):02d}", hd=hd)
    html = urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=30
    ).read().decode("utf-8", "replace")
    print(json.dumps(asdict(parse_before(html)), ensure_ascii=False, indent=2))
