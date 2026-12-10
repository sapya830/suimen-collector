"""archive -> features_pools.db : 2連複・拡連複・3連複・複勝の確定オッズと払戻（2017〜）。
アーカイブは読み取り専用（mode=ro&immutable=1）。features_base.db にない券種だけを足す派生DB。
使い方: python3 -u pools_build.py <archive.db> <out.db> [start_year] [end_year]"""
import sqlite3,sys,os,time,numpy as np,pandas as pd
SRC='file:%s?mode=ro&immutable=1'%sys.argv[1]; OUT=sys.argv[2]
START=int(sys.argv[3]) if len(sys.argv)>3 else 2017
END=int(sys.argv[4]) if len(sys.argv)>4 else 2025
A=sqlite3.connect(SRC,uri=True)
def RS(q,params=()):
    global A
    for k in range(8):
        try: return pd.read_sql(q,A,params=params)
        except sqlite3.DatabaseError as e:
            print('retry',k,e,flush=True); time.sleep(2+k*2); A.close(); A=sqlite3.connect(SRC,uri=True)
    raise RuntimeError('read failed')
if START==2017 and os.path.exists(OUT): os.remove(OUT)
O=sqlite3.connect(OUT)
f=lambda s:pd.to_numeric(s,errors='coerce')
def key(df):
    df['race_key']=(f(df.kaisai_nen+df.kaisai_tsukihi)*10000+f(df.kyoteijo_code)*100+f(df.race_no)).astype('int64');return df
C2F=[a*10+b for a in range(1,7) for b in range(a+1,7)]                                   # 15
C3F=[a*100+b*10+c for a in range(1,7) for b in range(a+1,7) for c in range(b+1,7)]       # 20
def parse1(s,w,combos):
    """組番w桁+オッズ6桁(×10)"""
    out=np.full(len(combos),np.nan,dtype='float32'); s=s or ''; idx={c:i for i,c in enumerate(combos)}
    for i in range(0,len(s)-(w+5),w+6):
        c=s[i:i+w]; v=s[i+w:i+w+6]
        if c.isdigit() and v.isdigit():
            j=idx.get(int(c)); x=int(v)
            if j is not None and 0<x<99999: out[j]=x/10
    return out.tobytes()
def parse2(s,w,combos):
    """組番w桁+下限6桁+上限6桁 → (下限,上限)を並べた2*n配列"""
    n=len(combos); out=np.full(2*n,np.nan,dtype='float32'); s=s or ''; idx={c:i for i,c in enumerate(combos)}
    for i in range(0,len(s)-(w+11),w+12):
        c=s[i:i+w]; a=s[i+w:i+w+6]; b=s[i+w+6:i+w+12]
        if c.isdigit() and a.isdigit() and b.isdigit():
            j=idx.get(int(c))
            if j is not None and 0<int(a)<99999: out[j]=int(a)/10; out[n+j]=int(b)/10
    return out.tobytes()
for y in range(START,END+1):
    Y=str(y); t0=time.time(); print(Y,flush=True)
    o={}
    for t,c in [('brd_o2','odds_nirempuku'),('brd_o3','odds_kakurempuku'),('brd_o5','odds_sanrempuku'),('brd_o1','odds_fukusho')]:
        o[t]=key(RS(f"select kaisai_nen,kaisai_tsukihi,kyoteijo_code,race_no,{c} s from {t} where kaisai_nen=?",(Y,))).drop_duplicates('race_key').set_index('race_key').s
    ks=o['brd_o5'].index
    od=pd.DataFrame({'race_key':ks,
        'o2f':[parse1(o['brd_o2'].get(k),2,C2F) for k in ks],
        'owide':[parse2(o['brd_o3'].get(k),2,C2F) for k in ks],
        'o3f':[parse1(s,3,C3F) for s in o['brd_o5']],
        'oplace':[parse2(o['brd_o1'].get(k),1,[1,2,3,4,5,6]) for k in ks]})
    od.to_sql('odds',O,if_exists='append',index=False)
    spec=[('2f','nirempuku',3),('wide','kakurempuku',7),('3f','sanrempuku',3),('place','fukusho',4)]
    cols=[]
    for _,nm,k in spec:
        for i in range(1,k+1): cols+= [f'haraimodoshi_{nm}_{i}a',f'haraimodoshi_{nm}_{i}b']
    p=key(RS("select kaisai_nen,kaisai_tsukihi,kyoteijo_code,race_no,"+','.join(cols)+" from brd_r2 where kaisai_nen=?",(Y,)))
    rows=[]
    for bt,nm,k in spec:
        for i in range(1,k+1):
            c=f(p[f'haraimodoshi_{nm}_{i}a'].astype(str).str.strip()); a=f(p[f'haraimodoshi_{nm}_{i}b'].astype(str).str.strip())
            rows.append(pd.DataFrame({'race_key':p.race_key,'bet_type':bt,'combo':c,'amount':a}).dropna())
    pd.concat(rows).astype({'combo':int,'amount':int}).drop_duplicates().to_sql('payout',O,if_exists='append',index=False)
    O.commit(); print(Y,'races',len(od),'sec',int(time.time()-t0),flush=True)
if END==2025:
    for s in ["create unique index ix_o on odds(race_key)","create index ix_p on payout(race_key,bet_type)","create table meta(k text,v text)"]: O.execute(s)
    O.executemany("insert into meta values(?,?)",[('source','archive/pckyotei_2011_2025.db (read-only)'),('built',time.strftime('%Y-%m-%d')),
        ('odds','float32 blob, mostly final odds. o2f/o3f: C2F 12..56(15)/C3F 123..456(20). owide/oplace: [lo*n, hi*n]. NaN=missing')])
    O.commit()
print('DONE',flush=True)
