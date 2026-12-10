import sqlite3
c=sqlite3.connect("file:suimen.db?mode=ro",uri=True,timeout=60); c.execute("PRAGMA busy_timeout=60000")
q="""select substr(r.race_date,1,7) m, count(*) races,
 sum(exists(select 1 from before_info b where b.race_id=r.id)) bi,
 sum(exists(select 1 from before_entry b where b.race_id=r.id)) be,
 sum(exists(select 1 from result x where x.race_id=r.id)) res,
 sum(exists(select 1 from payout p where p.race_id=r.id)) pay,
 sum(exists(select 1 from race_condition p where p.race_id=r.id)) rc,
 sum(exists(select 1 from program_entry p where p.race_id=r.id)) prog
 from race r where r.race_date>='2024-01-01' group by m order by m"""
for row in c.execute(q): print(row)
