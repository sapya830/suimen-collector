"""パース補助：全角→半角正規化、安全な数値変換など。"""
from __future__ import annotations

# 全角英数記号 → 半角
_Z2H = {ord(z): ord(h) for z, h in zip(
    "０１２３４５６７８９ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺ．－：／",
    "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ.-:/",
)}
# 全角空白 → 半角空白
_Z2H[0x3000] = 0x20


def z2h(s: str) -> str:
    """全角英数記号・空白を半角化。"""
    return s.translate(_Z2H)


def to_float(s: str | None):
    if s is None:
        return None
    s = z2h(s).strip()
    if s in ("", ".", "-", "."):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def to_int(s: str | None):
    if s is None:
        return None
    s = z2h(s).strip()
    if not s:
        return None
    try:
        return int(s)
    except ValueError:
        return None


def clean_name(s: str) -> str:
    """選手名の全角空白を除去して連結。"""
    return s.replace("\u3000", "").replace(" ", "").strip()


def decode_cp932(raw: bytes) -> list[str]:
    """CP932(Shift-JIS)のバイト列を行リストへ。改行は CRLF/NEL 混在に対応。"""
    text = raw.decode("cp932", errors="replace")
    # NEL(U+0085)・CR・LF いずれも行区切りとして扱う
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u0085", "\n")
    return text.split("\n")
