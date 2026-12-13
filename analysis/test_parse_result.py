"""parse_result の確認: サンプルページを読み、K取込済みの同じレース（あれば）と突き合わせる。DBは読み取りのみ。"""
import sys, sqlite3
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from collector.parse_result import parse_result
for f, rid in ((ROOT / "analysis/wf/raceresult_sample_2_1.html", None), (ROOT / "analysis/wf/raceresult_sample_2_8.html", None)):
    r = parse_result(f.read_text(encoding="utf-8"))
    print(f.name, r if r is None else {"rows": r["rows"], "payouts": r["payouts"], "kimarite": r["kimarite"]})
c = sqlite3.connect(f"file:{ROOT/'suimen.db'}?mode=ro", uri=True)
rid = c.execute("SELECT id FROM race WHERE race_date='2026-12-10' AND jcd=2 AND race_no=1").fetchone()[0]
print("DB K result:", c.execute("select lane,rank,reg_no,name,entry_course,start_timing,race_time,kimarite from result where race_id=? order by rank", (rid,)).fetchall())
print("DB payout:", c.execute("select bet_type,combo,amount from payout where race_id=?", (rid,)).fetchall())
