"""レーサー期別成績（ファン手帳）のダウンロード。

配布URL: boatrace.jp/static_extra/pc_static/download/data/kibetsu/fanYYMM.lzh
  前期 = fanYY10 （5〜10月に適用）
  後期 = fanYY04 （11〜4月に適用 … 翌年4月ファイル）
半年に1回更新。最新の存在するファイルを自動選択する。
"""
from __future__ import annotations

import urllib.error
import urllib.request
from datetime import date

from .config import USER_AGENT
from .download import decompress

FAN_URL = ("https://www.boatrace.jp/static_extra/pc_static/download/"
           "data/kibetsu/{name}.lzh")


def candidate_names(today: date | None = None) -> list[str]:
    """新しい順に fanYYMM 候補を並べる。"""
    d = today or date.today()
    yy = d.year % 100
    names = []
    # 直近3期分を新しい順に
    for y, mm in [(yy, 10), (yy, 4), (yy - 1, 10), (yy - 1, 4)]:
        names.append(f"fan{y:02d}{mm:02d}")
    # 適用期に合わせて並べ替え（前期=5-10月, 後期=11-4月）
    if d.month >= 11 or d.month <= 4:
        order = [f"fan{yy:02d}04", f"fan{(yy-1):02d}10", f"fan{yy:02d}10"]
    else:
        order = [f"fan{yy:02d}10", f"fan{yy:02d}04", f"fan{(yy-1):02d}10"]
    seen = set()
    ranked = [x for x in order + names if not (x in seen or seen.add(x))]
    return ranked


def download_fan(name: str, timeout: int = 30) -> bytes:
    url = FAN_URL.format(name=name)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status}")
        return resp.read()


def fetch_latest_fan(today: date | None = None) -> tuple[str, bytes]:
    """最新の存在するファン手帳を取得。(fan名, CP932テキストのバイト列) を返す。"""
    last_err = None
    for name in candidate_names(today):
        try:
            raw = download_fan(name)
            return name, decompress(raw)
        except (urllib.error.HTTPError, urllib.error.URLError, RuntimeError) as e:
            last_err = e
            continue
    raise RuntimeError(f"利用可能なファン手帳が見つかりません: {last_err}")


if __name__ == "__main__":
    name, raw = fetch_latest_fan()
    print(f"latest fan: {name} -> {len(raw)} bytes")
