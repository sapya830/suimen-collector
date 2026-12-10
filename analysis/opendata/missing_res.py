import sqlite3, collections
c=sqlite3.connect("file:suimen.db?mode=ro",uri=True,timeout=60); c.execute("PRAGMA busy_timeout=60000")
rows=c.execute("""select race_date,jcd,count(*),sum(exists(select 1 from result x where x.race_id=r.id)) from race r
 where race_date between '2026-11-01' and '2026-11-30' group by race_date,jcd""").fetchall()
miss=[(d,j,n,k) for d,j,n,k in rows if k<n]
print("venue-days",len(rows),"with missing",len(miss)); print("all-missing",sum(1 for m in miss if m[3]==0))
print(collections.Counter(m[1] for m in miss).most_common(10)); print(collections.Counter(m[0] for m in miss).most_common(10)); print(miss[:15])
