import sqlite3
c=sqlite3.connect("file:suimen.db?mode=ro",uri=True,timeout=60)
rid=c.execute("select id from race where race_date='2026-12-08' and jcd=3 and race_no=1").fetchone()[0]
for t in ["race","program_entry","before_info","before_entry","result","race_condition","payout"]:
    col="id" if t=="race" else "race_id"
    cur=c.execute(f"select * from {t} where {col}=? limit 3",(rid,)); print(t,[d[0] for d in cur.description]); [print("  ",r) for r in cur]
print(c.execute("select distinct bet_type from payout limit 10").fetchall())
print(c.execute("select distinct wind_dir, wind_dir_code from before_info limit 20").fetchall())
print(c.execute("select distinct weather from before_info").fetchall())
print(c.execute("select distinct rank from result where race_id in (select id from race where race_date>='2026-11-01')").fetchall())
