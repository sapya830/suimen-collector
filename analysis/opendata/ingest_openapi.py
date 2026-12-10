"""data/opendata/raw/*.json.gz → analysis/opendata/opendata.db（suimen.db と同じテーブル名・列名＋追加列）。
本番 suimen.db には書き込まない。キーは (race_date, jcd, race_no)。"""
import gzip, json, sqlite3
from pathlib import Path
RAW = Path("data/opendata/raw"); DB = Path("analysis/opendata/opendata.db")
WEATHER = {1: "晴", 2: "曇り", 3: "雨", 4: "雪", 5: "霧", 6: "台風"}
WIND = {1:"北",2:"北北東",3:"北東",4:"東北東",5:"東",6:"東南東",7:"南東",8:"南南東",9:"南",10:"南南西",11:"南西",12:"西南西",13:"西",14:"西北西",15:"北西",16:"北北西",17:None}
TECH = {1:"逃げ",2:"差し",3:"まくり",4:"まくり差し",5:"抜き",6:"恵まれ"}
GRADE = {1:"A1",2:"A2",3:"B1",4:"B2"}
BT = {"trifecta":"3t","trio":"3f","exacta":"2t","quinella":"2f","quinella_place":"2w","win":"win","place":"place"}
schema = """
CREATE TABLE IF NOT EXISTS race (id INTEGER PRIMARY KEY AUTOINCREMENT, race_date TEXT, jcd INTEGER, race_no INTEGER, grade_class TEXT, distance_m INTEGER,
  close_at TEXT, title TEXT, subtitle TEXT, grade_number INTEGER, day_number INTEGER, day_source TEXT, UNIQUE(race_date,jcd,race_no));
CREATE TABLE IF NOT EXISTS program_entry (race_id INTEGER, lane INTEGER, reg_no INTEGER, name TEXT, age INTEGER, branch_number INTEGER, weight REAL, grade TEXT,
  nat_win REAL, nat_top2 REAL, nat_top3 REAL, loc_win REAL, loc_top2 REAL, loc_top3 REAL, motor_no INTEGER, motor_top2 REAL, motor_top3 REAL,
  boat_no INTEGER, boat_top2 REAL, boat_top3 REAL, f_count INTEGER, l_count INTEGER, avg_st REAL, PRIMARY KEY(race_id,lane));
CREATE TABLE IF NOT EXISTS before_info (race_id INTEGER PRIMARY KEY, temp_c REAL, weather TEXT, wind_speed_m INTEGER, wind_dir_code INTEGER, wind_dir TEXT,
  water_temp_c REAL, wave_cm INTEGER, fetched_at TEXT);
CREATE TABLE IF NOT EXISTS before_entry (race_id INTEGER, lane INTEGER, name TEXT, exhibition REAL, tilt REAL, weight_kg REAL, ex_course INTEGER, ex_st TEXT,
  weight_adj REAL, new_propeller INTEGER, parts TEXT, parts_count INTEGER, PRIMARY KEY(race_id,lane));
CREATE TABLE IF NOT EXISTS race_condition (race_id INTEGER PRIMARY KEY, weather TEXT, wind_dir TEXT, wind_speed_m INTEGER, wave_cm INTEGER,
  wind_dir_code INTEGER, temp_c REAL, water_temp_c REAL, remarks TEXT, refunds TEXT);
CREATE TABLE IF NOT EXISTS result (race_id INTEGER, lane INTEGER, rank TEXT, reg_no INTEGER, name TEXT, entry_course INTEGER, start_timing TEXT,
  kimarite TEXT, place_number INTEGER, PRIMARY KEY(race_id,lane));
CREATE TABLE IF NOT EXISTS payout (race_id INTEGER, bet_type TEXT, combo TEXT, amount INTEGER, seq INTEGER, PRIMARY KEY(race_id,bet_type,seq));
"""
con = sqlite3.connect(DB); con.executescript(schema)
n = 0
import sys
for f in sorted(RAW.glob(sys.argv[1] if len(sys.argv) > 1 else "*.json.gz")):
    d = json.loads(gzip.decompress(f.read_bytes()))
    for jcd, s in d["programs"]["stadiums"].items():
        for rno, r in s["races"].items():
            ca = (r.get("closed_at") or "")[11:16] or None
            con.execute("INSERT OR IGNORE INTO race(race_date,jcd,race_no) VALUES(?,?,?)", (r["date"], int(jcd), int(rno)))
            rid = con.execute("SELECT id FROM race WHERE race_date=? AND jcd=? AND race_no=?", (r["date"], int(jcd), int(rno))).fetchone()[0]
            con.execute("UPDATE race SET grade_class=?,distance_m=?,close_at=?,title=?,subtitle=?,grade_number=?,day_number=?,day_source=? WHERE id=?",
                        (r.get("subtitle"), r.get("distance"), ca, r.get("title"), r.get("subtitle"), r.get("grade_number"), r.get("day_number"), r.get("day_number_source"), rid))
            for ln, x in (r.get("racers") or {}).items():
                con.execute("INSERT OR REPLACE INTO program_entry VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (rid, int(ln), x.get("number"), x.get("name"), x.get("age"),
                    x.get("branch_number"), x.get("weight"), GRADE.get(x.get("rank_number")), x.get("national_win_rate"), x.get("national_top_2_percent"), x.get("national_top_3_percent"),
                    x.get("local_win_rate"), x.get("local_top_2_percent"), x.get("local_top_3_percent"), x.get("motor_number"), x.get("motor_top_2_percent"), x.get("motor_top_3_percent"),
                    x.get("boat_number"), x.get("boat_top_2_percent"), x.get("boat_top_3_percent"), x.get("flying_count"), x.get("late_count"), x.get("average_start_timing")))
            p = r.get("preview")
            if p and p.get("racers"):
                con.execute("INSERT OR REPLACE INTO before_info VALUES(?,?,?,?,?,?,?,?,?)", (rid, p.get("air_temperature"), WEATHER.get(p.get("weather_number")), p.get("wind_speed"),
                    p.get("wind_direction_number"), WIND.get(p.get("wind_direction_number")), p.get("water_temperature"), p.get("wave_height"), "openapi"))
                for ln, x in p["racers"].items():
                    parts = x.get("parts") or []
                    con.execute("INSERT OR REPLACE INTO before_entry VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (rid, int(ln), None, x.get("exhibition_time"), x.get("tilt_adjustment"),
                        x.get("weight"), x.get("course_number"), x.get("start_timing_source"), x.get("weight_adjustment"), int(x.get("propeller") == "新"),
                        ",".join(str(q.get("number")) for q in parts), len(parts)))
            res = r.get("result")
            if res and res.get("racers") and any((v.get("place_number") or 0) for v in res["racers"].values()):
                con.execute("INSERT OR REPLACE INTO race_condition VALUES(?,?,?,?,?,?,?,?,?,?)", (rid, WEATHER.get(res.get("weather_number")), WIND.get(res.get("wind_direction_number")),
                    res.get("wind_speed"), res.get("wave_height"), res.get("wind_direction_number"), res.get("air_temperature"), res.get("water_temperature"), res.get("remarks"), json.dumps(res.get("refunds") or [])))
                for ln, x in res["racers"].items():
                    pn = x.get("place_number"); src = x.get("place_number_source")
                    rank = f"{pn:02d}" if pn and pn <= 6 else src
                    st = x.get("start_timing")
                    con.execute("INSERT OR REPLACE INTO result VALUES(?,?,?,?,?,?,?,?,?)", (rid, int(ln), rank, x.get("number"), x.get("name"), x.get("course_number"),
                        None if st is None else f"{st:.2f}", TECH.get(res.get("technique_number")) if pn == 1 else None, pn))
                for k, lst in (res.get("payouts") or {}).items():
                    for i, q in enumerate(lst):
                        cmb = (q.get("combination") or "").replace("=", "-") or None
                        con.execute("INSERT OR REPLACE INTO payout VALUES(?,?,?,?,?)", (rid, BT.get(k, k), cmb, q.get("amount"), i))
            n += 1
    con.commit()
print("races", n)
for t in ["race", "program_entry", "before_info", "before_entry", "result", "payout"]:
    print(t, con.execute(f"select count(*) from {t}").fetchone()[0])
