import sqlite3,json,sys
A='file:/mnt/c/Users/saqya/suimen-collector/archive/pckyotei_2011_2025.db?mode=ro'
c=sqlite3.connect(A,uri=True)
out={}
for (t,) in c.execute("select name from sqlite_master where type='table' order by name"):
    cols=[(r[1],r[2]) for r in c.execute(f'pragma table_info("{t}")')]
    idx=[r[1] for r in c.execute(f'pragma index_list("{t}")')]
    out[t]={'cols':cols,'idx':idx}
json.dump(out,open('/mnt/c/Users/saqya/suimen-collector/analysis/archive/schema.json','w'),ensure_ascii=False,indent=0)
S=sqlite3.connect('file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro',uri=True)
o2={}
for (t,) in S.execute("select name from sqlite_master where type='table' order by name"):
    o2[t]=[(r[1],r[2]) for r in S.execute(f'pragma table_info("{t}")')]
json.dump(o2,open('/mnt/c/Users/saqya/suimen-collector/analysis/archive/schema_suimen.json','w'),ensure_ascii=False,indent=0)
print('ok')
