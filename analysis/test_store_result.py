"""結果ページ取込の確認（本番DBには書かない）。今日の締切済み2レースを取得・解析し、
本番と同じスキーマの一時DBに保存してみる。2026-12-10"""
import sqlite3, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from collector.realtime import _polite_get
from collector.config import OWPC
from collector.parse_result import parse_result, store_result
src = sqlite3.connect(f"file:{ROOT/'suimen.db'}?mode=ro", uri=True)
schema = [r[0] for r in src.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name IN ('result','payout')")]
idx = [r[0] for r in src.execute("SELECT sql FROM sqlite_master WHERE type='index' AND tbl_name IN ('result','payout') AND sql IS NOT NULL")]
tmp = sqlite3.connect(tempfile.mktemp(suffix=".db"))
for q in schema + idx: tmp.execute(q)
races = src.execute("SELECT id, jcd, race_no FROM race WHERE race_date='2026-12-10' AND close_at < strftime('%H:%M','now','localtime','-15 minutes') ORDER BY close_at DESC LIMIT 2").fetchall()
for rid, jcd, rno in races:
    res = parse_result(_polite_get(OWPC + f"/raceresult?rno={rno}&jcd={jcd:02d}&hd=20261210"))
    n = store_result(tmp, rid, res) if res else 0
    n2 = store_result(tmp, rid, res) if res else 0   # 2回目は何も入らない（DO NOTHING）
    print(rid, jcd, rno, "rows", n, "again", n2, res["payouts"] if res else None)
print(tmp.execute("SELECT race_id, lane, rank, reg_no, name, entry_course, start_timing, race_time, kimarite FROM result ORDER BY race_id, rank").fetchall())
print(tmp.execute("SELECT * FROM payout").fetchall())
