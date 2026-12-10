import sqlite3, collections
c=sqlite3.connect("file:suimen.db?mode=ro",uri=True,timeout=60); c.execute("ATTACH 'file:analysis/opendata/opendata.db?mode=ro' AS o")
q="""select x.rank, ox.rank, count(*) from race r join o.race y on y.race_date=r.race_date and y.jcd=r.jcd and y.race_no=r.race_no
 join result x on x.race_id=r.id join o.result ox on ox.race_id=y.id and ox.lane=x.lane where x.rank<>ox.rank or x.rank is null group by 1,2"""
for row in c.execute(q): print(row)
