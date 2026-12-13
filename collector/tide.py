"""潮汐データ（上げ潮/下げ潮・満潮/干潮の判定）。

出典: tide736.net の潮汐API（海上保安庁「日本沿岸潮汐調和定数表」に基づく推算値）。
公式サイト: https://tide736.net/ 。当サイトは航海用の公式潮汐表の代替ではない旨を
明記しているため、本システムでも「推算値による目安」として扱う。

会場→観測点の対応は、tide736.net API が返す港名で実在照合済み(15/15一致)。
淡水場(潮の影響なし)は対象外。
"""
from __future__ import annotations

import json
import urllib.request
from dataclasses import dataclass
from datetime import datetime, date

API_URL = "https://tide736.net/api/get_tide.php"

# jcd -> (都道府県コード, 港コード, 港名)
TIDE_STATIONS: dict[int, tuple[int, int, str]] = {
    3:  (12, 17, "市川"),         # 江戸川
    4:  (13, 3,  "羽田"),         # 平和島
    6:  (22, 18, "舞阪"),         # 浜名湖
    7:  (23, 9,  "蒲郡"),         # 蒲郡
    8:  (23, 15, "常滑"),         # 常滑
    9:  (24, 2,  "津"),           # 津
    14: (36, 5,  "土佐泊"),       # 鳴門
    15: (37, 10, "丸亀"),         # 丸亀
    16: (33, 7,  "下津井"),       # 児島
    17: (34, 23, "厳島"),         # 宮島
    18: (35, 10, "徳山"),         # 徳山
    19: (35, 19, "下関第１突堤"), # 下関
    20: (40, 10, "若松"),         # 若松
    22: (40, 20, "博多船だまり"), # 福岡
    24: (42, 50, "大村"),         # 大村
}


def seed_tide_stations(conn) -> int:
    rows = [(jcd, pc, hc, name) for jcd, (pc, hc, name) in TIDE_STATIONS.items()]
    conn.executemany(
        """INSERT INTO venue_tide_station(jcd,pref_code,harbor_code,harbor_name)
           VALUES(?,?,?,?)
           ON CONFLICT(jcd) DO UPDATE SET
            pref_code=excluded.pref_code, harbor_code=excluded.harbor_code,
            harbor_name=excluded.harbor_name""",
        rows,
    )
    conn.commit()
    return len(rows)


@dataclass
class TideState:
    level_cm: float | None       # その時刻の推算潮位(cm)
    phase: str                   # "上げ潮" / "下げ潮" / "満潮" / "干潮"
    prev_event: str | None       # 直前のイベント種別("満潮"/"干潮")
    prev_time: str | None
    next_event: str | None
    next_time: str | None
    moon_title: str | None       # 大潮/中潮/小潮/長潮/若潮


_DAY_CACHE: dict = {}


def fetch_tide_day(pref_code: int, harbor_code: int, d: date, timeout: int = 15) -> dict:
    """指定日の潮汐データ(1日分)を取得。2026-12-10: 同じ港・日付は6時間メモリに保持（出走表のたびに外部APIを呼んでいた）。"""
    import time as _t
    key = (pref_code, harbor_code, d.isoformat())
    hit = _DAY_CACHE.get(key)
    if hit and _t.time() - hit[0] < 6 * 3600:
        return hit[1]
    data = _fetch_tide_day(pref_code, harbor_code, d, timeout)
    _DAY_CACHE[key] = (_t.time(), data)
    return data


def _fetch_tide_day(pref_code: int, harbor_code: int, d: date, timeout: int = 15) -> dict:
    url = (f"{API_URL}?pc={pref_code}&hc={harbor_code}"
           f"&yr={d.year}&mn={d.month}&dy={d.day}&rg=day")
    req = urllib.request.Request(url, headers={"User-Agent": "suimen-collector/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    if data.get("status") != 1:
        raise RuntimeError(data.get("message", "tide736 API error"))
    return data


def _to_minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def tide_state_at(data: dict, when: datetime) -> TideState:
    """取得済みデータから任意時刻の潮の状態を判定する。

    満潮/干潮の前後30分は「満潮」「干潮」、それ以外は前後の高低から
    上げ潮/下げ潮を判定する（海水面が上昇中か下降中か）。
    """
    iso = when.strftime("%Y-%m-%d")
    chart = data["tide"]["chart"].get(iso)
    if not chart:
        raise ValueError(f"{iso} のデータがありません")

    now_min = when.hour * 60 + when.minute
    events = []
    for e in chart.get("flood", []):
        events.append((_to_minutes(e["time"]), "満潮", e["time"], e["cm"]))
    for e in chart.get("edd", []):
        events.append((_to_minutes(e["time"]), "干潮", e["time"], e["cm"]))
    events.sort(key=lambda x: x[0])

    # 現在時刻の推算潮位(20分刻みのtide配列から最近傍)
    level = None
    best_diff = 10 ** 9
    for t in chart.get("tide", []):
        tm = _to_minutes(t["time"]) if t["time"] != "24:00" else 24 * 60
        diff = abs(tm - now_min)
        if diff < best_diff:
            best_diff = diff
            level = t["cm"]

    prev_ev = next((e for e in reversed(events) if e[0] <= now_min), None)
    next_ev = next((e for e in events if e[0] > now_min), None)

    # 満潮/干潮の前後30分は該当フェーズとする
    phase = None
    for tm, kind, _, _ in events:
        if abs(tm - now_min) <= 30:
            phase = kind
            break
    if phase is None:
        if prev_ev and next_ev:
            phase = "上げ潮" if prev_ev[1] == "干潮" else "下げ潮"
        elif next_ev:
            phase = "上げ潮" if next_ev[1] == "満潮" else "下げ潮"
        elif prev_ev:
            phase = "下げ潮" if prev_ev[1] == "満潮" else "上げ潮"
        else:
            phase = "不明"

    moon_title = chart.get("moon", {}).get("title")
    return TideState(
        level_cm=level, phase=phase,
        prev_event=prev_ev[1] if prev_ev else None,
        prev_time=prev_ev[2] if prev_ev else None,
        next_event=next_ev[1] if next_ev else None,
        next_time=next_ev[2] if next_ev else None,
        moon_title=moon_title,
    )


def get_tide_state(jcd: int, when: datetime) -> TideState | None:
    """会場コードと時刻から潮の状態を取得。淡水場等、対象外ならNone。"""
    station = TIDE_STATIONS.get(jcd)
    if not station:
        return None
    pc, hc, _ = station
    data = fetch_tide_day(pc, hc, when.date())
    return tide_state_at(data, when)


if __name__ == "__main__":
    import sys
    jcd = int(sys.argv[1])
    when = datetime.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else datetime.now()
    st = get_tide_state(jcd, when)
    print(st)
