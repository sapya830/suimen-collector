"""opendata.db（Open API）から本番 suimen.db へ「欠けている分だけ」追加する。既存行は一切上書きしない。
対象: result / payout(3t,3f,2t,2f) / race_condition … 本番に結果が1行も無いレース
      before_info / before_entry …… 本番に直前情報が無いレース（before_info.fetched_at='openapi' で識別可能）
レースが本番の race 表に無い場合は作らない。追加した race_id は analysis/opendata/filled_<日時>.json に記録（取り消し用）。
使い方: python fill_production.py [--apply]   （--apply なしは件数の確認だけ）"""
import json, sqlite3, sys
from datetime import datetime
APPLY = "--apply" in sys.argv
RANK = {"エ": "S0", "不": "S0", "失": "S0", "沈": "S0", "落": "S0", "転": "S0", "妨": "S1", "欠": "K0", "_": "00"}
c = sqlite3.connect("suimen.db", timeout=120); c.execute("PRAGMA busy_timeout=120000")
c.execute("ATTACH 'analysis/opendata/opendata.db' AS o")
c.execute("""CREATE TEMP TABLE m AS SELECT r.id sid, x.id xid FROM race r JOIN o.race x
  ON x.race_date=r.race_date AND x.jcd=r.jcd AND x.race_no=r.race_no""")
need_res = [r for r in c.execute("""SELECT sid, xid FROM m WHERE NOT EXISTS(SELECT 1 FROM result WHERE race_id=sid)
  AND EXISTS(SELECT 1 FROM o.result WHERE race_id=xid AND place_number IS NOT NULL)""")]
need_bef = [r for r in c.execute("""SELECT sid, xid FROM m WHERE NOT EXISTS(SELECT 1 FROM before_entry WHERE race_id=sid)
  AND NOT EXISTS(SELECT 1 FROM before_info WHERE race_id=sid) AND EXISTS(SELECT 1 FROM o.before_entry WHERE race_id=xid AND exhibition IS NOT NULL)""")]
print("結果を追加するレース", len(need_res), " 直前情報を追加するレース", len(need_bef))
if not APPLY: sys.exit(0)
log = {"at": datetime.now().isoformat(timespec="seconds"), "result_race_ids": [], "before_race_ids": []}
for sid, xid in need_res:
    for ln, rank, reg, name, ec, st, km, ex in c.execute("SELECT x.lane, x.rank, x.reg_no, x.name, x.entry_course, x.start_timing, x.kimarite, b.exhibition FROM o.result x LEFT JOIN o.before_entry b ON b.race_id=x.race_id AND b.lane=x.lane WHERE x.race_id=?", (xid,)).fetchall():
        c.execute("INSERT OR IGNORE INTO result(race_id,lane,rank,reg_no,name,entry_course,start_timing,kimarite,exhibition) VALUES(?,?,?,?,?,?,?,?,?)",
                  (sid, ln, RANK.get(rank, rank), reg, name, ec, st, km, ex))
    for bt, combo, amt in c.execute("SELECT bet_type, combo, amount FROM o.payout WHERE race_id=? AND seq=0 AND bet_type IN ('3t','3f','2t','2f')", (xid,)).fetchall():
        c.execute("INSERT OR IGNORE INTO payout(race_id,bet_type,combo,amount) VALUES(?,?,?,?)", (sid, bt, combo, amt))
    rc = c.execute("SELECT weather, wind_dir, wind_speed_m, wave_cm FROM o.race_condition WHERE race_id=?", (xid,)).fetchone()
    if rc: c.execute("INSERT OR IGNORE INTO race_condition(race_id,weather,wind_dir,wind_speed_m,wave_cm) VALUES(?,?,?,?,?)", (sid, *rc))
    log["result_race_ids"].append(sid)
for sid, xid in need_bef:
    bi = c.execute("SELECT temp_c, weather, wind_speed_m, wind_dir_code, wind_dir, water_temp_c, wave_cm FROM o.before_info WHERE race_id=?", (xid,)).fetchone()
    if bi: c.execute("INSERT OR IGNORE INTO before_info(race_id,temp_c,weather,wind_speed_m,wind_dir_code,wind_dir,water_temp_c,wave_cm,fetched_at) VALUES(?,?,?,?,?,?,?,?,'openapi')", (sid, *bi))
    for row in c.execute("SELECT lane, exhibition, tilt, weight_kg, ex_course, ex_st FROM o.before_entry WHERE race_id=?", (xid,)).fetchall():
        c.execute("INSERT OR IGNORE INTO before_entry(race_id,lane,exhibition,tilt,weight_kg,ex_course,ex_st) VALUES(?,?,?,?,?,?,?)", (sid, *row))
    log["before_race_ids"].append(sid)
c.commit()
f = f"analysis/opendata/filled_{datetime.now():%Y%m%d_%H%M}.json"; open(f, "w").write(json.dumps(log))
print("done", len(log["result_race_ids"]), len(log["before_race_ids"]), f)
