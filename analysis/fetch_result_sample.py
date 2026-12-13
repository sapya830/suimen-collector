"""raceresult ページのサンプル取得（パーサ作成用・1ページのみ）。2026-12-10"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from collector.realtime import _polite_get
from collector.config import OWPC
jcd, rno, hd = sys.argv[1], sys.argv[2], sys.argv[3]
html = _polite_get(OWPC + f"/raceresult?rno={rno}&jcd={int(jcd):02d}&hd={hd}")
out = Path(__file__).resolve().parent / "wf" / f"raceresult_sample_{jcd}_{rno}.html"
out.write_text(html, encoding="utf-8"); print(out, len(html))
