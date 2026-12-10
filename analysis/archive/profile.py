import sqlite3,json,collections,time
A='file:/mnt/c/Users/saqya/suimen-collector/archive/pckyotei_2011_2025.db?mode=ro'
OUT='/mnt/c/Users/saqya/suimen-collector/analysis/archive/'
c=sqlite3.connect(A,uri=True)
tabs=[r[0] for r in c.execute("select name from sqlite_master where type='table' order by name")]
res={}
for t in tabs:
    t0=time.time()
    cols=[r[1] for r in c.execute(f'pragma table_info("{t}")')]
    d={'n':c.execute(f'select count(*) from "{t}"').fetchone()[0]}
    if 'kaisai_nen' in cols:
        d['by_year']=dict(c.execute(f'select kaisai_nen,count(*) from "{t}" group by kaisai_nen').fetchall())
        if 'kaisai_tsukihi' in cols:
            d['min']=c.execute(f'select min(kaisai_nen||kaisai_tsukihi) from "{t}"').fetchone()[0]
            d['max']=c.execute(f'select max(kaisai_nen||kaisai_tsukihi) from "{t}"').fetchone()[0]
    # sample: up to 3 slices
    rows=[]
    if 'kaisai_nen' in cols and 'kaisai_tsukihi' in cols:
        for y in ('2012','2018','2025'):
            rows+=c.execute(f'select * from "{t}" where kaisai_nen=? limit 20000',(y,)).fetchall()
    else:
        rows=c.execute(f'select * from "{t}" limit 60000').fetchall()
    prof={}
    for i,col in enumerate(cols):
        vals=[r[i] for r in rows]
        nn=sum(1 for v in vals if v is None)
        blank=sum(1 for v in vals if isinstance(v,str) and v.strip(' 　')=='')
        cnt=collections.Counter(vals)
        types=collections.Counter(type(v).__name__ for v in vals)
        prof[col]={'null':nn,'blank':blank,'nuniq':len(cnt),'types':dict(types),
                   'top':[(repr(k)[:60],v) for k,v in cnt.most_common(8)]}
    d['sample_n']=len(rows); d['prof']=prof
    d['example']=[repr(x)[:300] for x in rows[:1]]
    d['sec']=round(time.time()-t0,1)
    res[t]=d
    json.dump(res,open(OUT+'profile.json','w'),ensure_ascii=False,indent=0)
    print(t,d['n'],d['sec'],flush=True)
print('DONE')
