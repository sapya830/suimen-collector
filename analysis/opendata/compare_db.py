"""suimen.db（本番収集）と opendata.db（Open API）の件数・値の一致を確認。"""
import sqlite3, json
c = sqlite3.connect("file:suimen.db?mode=ro", uri=True, timeout=60); c.execute("PRAGMA busy_timeout=60000")
c.execute("ATTACH 'file:analysis/opendata/opendata.db?mode=ro' AS o")
c.execute("""CREATE TEMP TABLE m AS SELECT r.id sid, x.id xid, r.race_date d FROM race r JOIN o.race x
  ON x.race_date=r.race_date AND x.jcd=r.jcd AND x.race_no=r.race_no WHERE r.race_date BETWEEN '2026-06-01' AND '2026-12-09'""")
out = {}
q = """SELECT substr(d,1,7) mon, count(*) races,
 sum(EXISTS(SELECT 1 FROM result WHERE race_id=sid)) s_res, sum(EXISTS(SELECT 1 FROM o.result WHERE race_id=xid)) o_res,
 sum(EXISTS(SELECT 1 FROM payout WHERE race_id=sid AND bet_type='3t')) s_pay, sum(EXISTS(SELECT 1 FROM o.payout WHERE race_id=xid AND bet_type='3t')) o_pay,
 sum(EXISTS(SELECT 1 FROM before_entry WHERE race_id=sid)) s_be, sum(EXISTS(SELECT 1 FROM o.before_entry WHERE race_id=xid AND exhibition IS NOT NULL)) o_be,
 sum(EXISTS(SELECT 1 FROM odds_ts WHERE race_id=sid AND bet_type='3t')) s_odds,
 sum(EXISTS(SELECT 1 FROM odds_ts WHERE race_id=sid AND bet_type='3t') AND NOT EXISTS(SELECT 1 FROM payout WHERE race_id=sid AND bet_type='3t') AND EXISTS(SELECT 1 FROM o.payout WHERE race_id=xid AND bet_type='3t' AND amount IS NOT NULL)) gain
 FROM m GROUP BY mon ORDER BY mon"""
cols = ["mon","races","本番_結果","API_結果","本番_3連単払戻","API_3連単払戻","本番_直前","API_直前","本番_3連単オッズあり","オッズあり×本番払戻なし×API払戻あり"]
out["coverage"] = [dict(zip(cols, r)) for r in c.execute(q)]
for r in out["coverage"]: print(r)
# 値の一致
a = c.execute("""SELECT count(*), sum(abs(b.exhibition-ob.exhibition)<0.001), sum(abs(b.tilt-ob.tilt)<0.001), sum(b.ex_st=ob.ex_st), sum(b.ex_course=ob.ex_course)
 FROM m JOIN before_entry b ON b.race_id=sid JOIN o.before_entry ob ON ob.race_id=xid AND ob.lane=b.lane WHERE b.exhibition IS NOT NULL AND ob.exhibition IS NOT NULL""").fetchone()
out["before_entry_match"] = dict(zip(["rows","exhibition","tilt","ex_st","ex_course"], a)); print(out["before_entry_match"])
a = c.execute("""SELECT count(*), sum(p.combo=op.combo), sum(p.amount=op.amount) FROM m JOIN payout p ON p.race_id=sid AND p.bet_type='3t'
 JOIN o.payout op ON op.race_id=xid AND op.bet_type='3t' AND op.seq=0 WHERE p.amount IS NOT NULL""").fetchone()
out["payout3t_match"] = dict(zip(["rows","combo","amount"], a)); print(out["payout3t_match"])
a = c.execute("""SELECT count(*), sum(x.rank=ox.rank), sum(x.entry_course=ox.entry_course) FROM m JOIN result x ON x.race_id=sid JOIN o.result ox ON ox.race_id=xid AND ox.lane=x.lane""").fetchone()
out["result_match"] = dict(zip(["rows","rank","entry_course"], a)); print(out["result_match"])
a = c.execute("""SELECT count(*), sum(b.wind_speed_m=ob.wind_speed_m), sum(b.wind_dir_code=ob.wind_dir_code), sum(b.wave_cm=ob.wave_cm), sum(abs(b.temp_c-ob.temp_c)<0.01)
 FROM m JOIN before_info b ON b.race_id=sid JOIN o.before_info ob ON ob.race_id=xid""").fetchone()
out["before_info_match"] = dict(zip(["rows","wind_speed","wind_dir","wave","temp"], a)); print(out["before_info_match"])
json.dump(out, open("analysis/opendata/compare_db.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
