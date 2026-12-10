"""Boatrace Open API（GitHub Pages の静的JSON、公式サイトへはアクセスしない）から日付ごとのJSONを取得し gzip 保存。
使い方: python fetch_openapi.py 2026-06-01 2026-12-09   （各リクエスト間 2 秒）"""
import gzip, sys, time, urllib.request, urllib.error
from datetime import date, timedelta
from pathlib import Path
RAW = Path("data/opendata/raw"); RAW.mkdir(parents=True, exist_ok=True)
URL = "https://boatraceopenapi.github.io/{base}/v1/{y}/{d}.json"
d0, d1 = (date.fromisoformat(s) for s in sys.argv[1:3])
this_year = date.today().year
d = d0; t_all = time.time(); n_ok = n_404 = 0
while d <= d1:
    f = RAW / f"{d:%Y%m%d}.json.gz"
    if not f.exists() or d >= date.today() - timedelta(days=2):
        base = "api" if d.year >= this_year - 1 else "api-archive"
        url = URL.format(base=base, y=d.year, d=f"{d:%Y%m%d}")
        try:
            t = time.time()
            body = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "suimen-research/1.0"}), timeout=60).read()
            f.write_bytes(gzip.compress(body)); n_ok += 1
            print(d, len(body), f"{time.time()-t:.2f}s", flush=True)
        except urllib.error.HTTPError as e:
            n_404 += 1; print(d, "HTTP", e.code, flush=True)
        time.sleep(2)
    d += timedelta(days=1)
print("DONE ok", n_ok, "missing", n_404, f"{time.time()-t_all:.0f}s")
