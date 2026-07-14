"""公式LZH(番組表B/競走成績K)のダウンロードと解凍。

解凍は `lha`(lhasa) コマンドを利用（apt: `lhasa`）。
LZHは中身1ファイルの固定長テキスト(CP932)。戻り値はそのバイト列。
"""
from __future__ import annotations

import subprocess
import tempfile
from datetime import date
from pathlib import Path

import urllib.request

from .config import LZH_B_URL, LZH_K_URL, USER_AGENT


def _fmt(d: date) -> tuple[str, str]:
    return d.strftime("%Y%m"), d.strftime("%y%m%d")


def _url(kind: str, d: date) -> str:
    yyyymm, yymmdd = _fmt(d)
    tmpl = LZH_B_URL if kind == "B" else LZH_K_URL
    return tmpl.format(yyyymm=yyyymm, yymmdd=yymmdd)


def download_lzh(kind: str, d: date, timeout: int = 30) -> bytes:
    """kind='B'|'K'。LZHのバイト列を返す。404等は例外。"""
    url = _url(kind, d)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} for {url}")
        return resp.read()


def decompress(lzh_bytes: bytes) -> bytes:
    """LZHを解凍し、中の単一テキストファイルのバイト列(CP932のまま)を返す。"""
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        lzh = tdp / "in.lzh"
        lzh.write_bytes(lzh_bytes)
        # lha x: カレントに展開。出力先を td に固定。
        subprocess.run(
            ["lha", "xfq", str(lzh)], cwd=td, check=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        texts = [p for p in tdp.iterdir() if p.suffix.lower() != ".lzh"]
        if not texts:
            raise RuntimeError("解凍後にテキストが見つかりません")
        return texts[0].read_bytes()


def fetch_text(kind: str, d: date) -> bytes:
    """DL→解凍まで一括。CP932テキストのバイト列を返す。"""
    return decompress(download_lzh(kind, d))


if __name__ == "__main__":
    import sys
    kind = sys.argv[1] if len(sys.argv) > 1 else "B"
    d = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else date.today()
    raw = fetch_text(kind, d)
    print(f"{kind} {d} -> {len(raw)} bytes")
