import sqlite3,pandas as pd,collections
pd.set_option('display.width',250); pd.set_option('display.max_columns',40)
A=sqlite3.connect('file:/mnt/c/Users/saqya/suimen-collector/archive/pckyotei_2011_2025.db?mode=ro',uri=True)
S=sqlite3.connect('file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro',uri=True)
def P(*a): print(*a,flush=True)
f=lambda s:pd.to_numeric(s,errors='coerce')
sr=pd.read_sql("select id race_id,race_date,jcd,race_no from race where race_date>='2024' and race_date<'2026'",S)
sr['d']=sr.race_date.str.replace('-','')
key=['d','jcd','race_no','lane']
def ak(df):
    df['jcd']=f(df.kyoteijo_code);df['race_no']=f(df.race_no);df['lane']=f(df.teiban);return df
r3=ak(pd.read_sql("select kaisai_nen||kaisai_tsukihi d,kyoteijo_code,race_no,teiban,toroku_bango,chakujun,st,kigo,race_time from brd_r3 where kaisai_nen in ('2024','2025')",A))
sres=pd.read_sql("select r.race_id,r.lane,r.rank,r.reg_no,r.start_timing,r.race_time from result r join race x on x.id=r.race_id where x.race_date>='2024' and x.race_date<'2026'",S).merge(sr,on='race_id')
b=r3.merge(sres,on=key)
st_a=f(b.st)/100; st_s=f(b.start_timing.astype(str).str.replace('F','').str.replace('L',''))
ok=st_a.notna()&st_s.notna()
P('ST match (archive/100 vs suimen abs, F sign ignored)',((st_a-st_s).abs()<0.005)[ok].mean(), 'n',ok.sum())
rt_a=f(b.race_time_x.str.strip()); rt_s=b.race_time_y.astype(str).str.replace(r'\D','',regex=True).pipe(f)
ok=rt_a.notna()&rt_s.notna(); P('race_time match',(rt_a==rt_s)[ok].mean(),ok.sum())
# blank chakujun rows: archive empty while suimen has rank
bl=b[b.chakujun.str.strip()=='']
P('archive-blank-result boats',len(bl),'races',bl[['d','jcd','race_no']].drop_duplicates().shape[0])
P(bl.groupby(bl.d.str[:6]).size().to_dict())
P('blank by date top',bl.d.value_counts().head(10).to_dict())
P('blank reg also blank',(bl.toroku_bango.str.strip()=='').mean())
# only-archive races
ar=r3[['d','jcd','race_no']].drop_duplicates()
m=ar.merge(sr[['d','jcd','race_no']],how='left',indicator=True)
oa=m[m._merge=='left_only'].drop(columns='_merge')
x=r3.merge(oa[['d','jcd','race_no']])
P('only-archive races',len(oa),'boats with numeric chakujun',f(x.chakujun).notna().mean())
P('only-archive dates top',oa.d.value_counts().head(10).to_dict())
P('only-archive chakujun vals',collections.Counter(x.chakujun).most_common(8))
# do these days exist in suimen at all for that venue?
dv=sr[['d','jcd']].drop_duplicates(); y=oa.merge(dv,how='left',indicator=True)
P('only-archive: venue-day present in suimen?',y._merge.value_counts().to_dict())
P(y[y._merge=='both'].head(10).to_string())
# Dec 2025 coverage
P('archive max per table dec:',{t:A.execute(f"select max(kaisai_tsukihi),count(distinct kaisai_tsukihi) from {t} where kaisai_nen='2025' and kaisai_tsukihi>='1201'").fetchone() for t in ['brd_r3','brd_k3','brd_l3','brd_c3','brd_o6','brd_k2']})
P('archive r3 Dec nonblank by day',dict(A.execute("select kaisai_tsukihi,sum(trim(chakujun)<>'') from brd_r3 where kaisai_nen='2025' and kaisai_tsukihi>='1201' group by 1").fetchall()))
# k3 vs r3
k3=ak(pd.read_sql("select kaisai_nen||kaisai_tsukihi d,kyoteijo_code,race_no,teiban,chakujun ch3,tenji_time tt3 from brd_k3 where kaisai_nen='2024'",A))
z=r3[r3.d.str[:4]=='2024'].merge(k3,on=key,how='outer',indicator=True)
P('r3 vs k3 2024',z._merge.value_counts().to_dict(),'chakujun eq',(z.chakujun.str.strip()==z.ch3.str.strip())[z._merge=='both'].mean())
P(collections.Counter(zip(z.chakujun,z.ch3)).most_common(25))
# program
l3=ak(pd.read_sql("select kaisai_nen||kaisai_tsukihi d,kyoteijo_code,race_no,teiban,toroku_bango,kyubetsu,zenkoku_ritsu_1,zenkoku_ritsu_2,touchi_ritsu_1,motor_no,motor_ritsu_2,boat_no,boat_ritsu_2,taiju,nenrei from brd_l3 where kaisai_nen in ('2024','2025')",A))
pe=pd.read_sql("select p.race_id,p.lane,p.reg_no,p.grade,p.nat_win,p.nat_top2,p.loc_win,p.motor_no mno,p.motor_top2,p.boat_no bno,p.boat_top2,p.weight,p.age from program_entry p join race x on x.id=p.race_id where x.race_date>='2024' and x.race_date<'2026'",S).merge(sr,on='race_id')
P('suimen program by month',pe.groupby(pe.d.str[:6]).race_id.nunique().to_dict())
j=l3.merge(pe,on=key)
P('== program joined',len(j))
P(j[['toroku_bango','reg_no','kyubetsu','grade','zenkoku_ritsu_1','nat_win','zenkoku_ritsu_2','nat_top2','touchi_ritsu_1','loc_win','motor_no','mno','motor_ritsu_2','motor_top2','boat_no','bno','boat_ritsu_2','boat_top2','taiju','weight','nenrei','age']].head(4).to_string())
P('reg',(f(j.toroku_bango)==j.reg_no).mean(),'grade',(j.kyubetsu.str.strip()==j.grade.astype(str).str.strip()).mean(),
  'natwin',((f(j.zenkoku_ritsu_1)/100-j.nat_win).abs()<0.006).mean(),
  'nat2',((f(j.zenkoku_ritsu_2)/1000-j.nat_top2).abs()<0.06).mean(),
  'locwin',((f(j.touchi_ritsu_1)/100-j.loc_win).abs()<0.006).mean(),
  'motor_no',(f(j.motor_no)==j.mno).mean(),'motor2',((f(j.motor_ritsu_2)/1000-j.motor_top2).abs()<0.06).mean(),
  'boat_no',(f(j.boat_no)==j.bno).mean(),'boat2',((f(j.boat_ritsu_2)/1000-j.boat_top2).abs()<0.06).mean(),
  'age',(f(j.nenrei)==j.age).mean())
# before
c3=ak(pd.read_sql("select kaisai_nen||kaisai_tsukihi d,kyoteijo_code,race_no,teiban,taiju,tilt,tenji_time,tenji_shinnyu_course,tenji_st,tenji_kigo from brd_c3 where kaisai_nen in ('2024','2025')",A))
be=pd.read_sql("select b.race_id,b.lane,b.exhibition,b.tilt btilt,b.weight_kg,b.ex_course,b.ex_st from before_entry b join race x on x.id=b.race_id where x.race_date>='2024' and x.race_date<'2026'",S).merge(sr,on='race_id')
P('suimen before by month',be.groupby(be.d.str[:6]).race_id.nunique().to_dict())
k=c3.merge(be,on=key); P('== before joined',len(k))
P(k[['taiju','weight_kg','tilt','btilt','tenji_time','exhibition','tenji_shinnyu_course','ex_course','tenji_st','tenji_kigo','ex_st']].head(5).to_string())
est=f(k.ex_st.astype(str).str.replace('F','').str.replace('L',''))
P('tenji',((f(k.tenji_time)/100-k.exhibition).abs()<0.005).mean(),'tilt',((f(k.tilt)/10-k.btilt).abs()<0.01).mean(),
  'weight',((f(k.taiju)/10-k.weight_kg).abs()<0.05).mean(),'excourse',(f(k.tenji_shinnyu_course)==k.ex_course).mean(),
  'exst',((f(k.tenji_st)/100-est).abs()<0.005).mean())
# weather
c2=pd.read_sql("select kaisai_nen||kaisai_tsukihi d,kyoteijo_code,race_no,tenki_code,fusoku,hogaku_code,hako,kion,suion from brd_c2 where kaisai_nen in ('2024','2025')",A)
c2['jcd']=f(c2.kyoteijo_code);c2['race_no']=f(c2.race_no)
bi=pd.read_sql("select b.race_id,b.weather,b.wind_speed_m,b.wind_dir_code,b.wave_cm,b.temp_c,b.water_temp_c from before_info b join race x on x.id=b.race_id where x.race_date>='2024' and x.race_date<'2026'",S).merge(sr,on='race_id')
w=c2.merge(bi,on=['d','jcd','race_no']); P('== weather joined',len(w),'suimen before_info races',len(bi))
P('wind',(f(w.fusoku)==w.wind_speed_m).mean(),'wave',(f(w.hako)==w.wave_cm).mean(),'temp',((f(w.kion)/10-w.temp_c).abs()<0.05).mean(),'dir',(f(w.hogaku_code)==w.wind_dir_code).mean())
P(collections.Counter(zip(w.tenki_code,w.weather)).most_common(10))
# odds vs payout
o6=pd.read_sql("select kaisai_nen||kaisai_tsukihi d,kyoteijo_code,race_no,odds_sanrentan s from brd_o6 where kaisai_nen in ('2024','2025')",A)
o6['jcd']=f(o6.kyoteijo_code);o6['race_no']=f(o6.race_no)
pay=pd.read_sql("select p.race_id,p.combo,p.amount from payout p join race x on x.id=p.race_id where p.bet_type='3t' and x.race_date>='2024' and x.race_date<'2026'",S).merge(sr,on='race_id')
P('payout combo sample',pay.combo.head(3).tolist())
pay['c']=pay.combo.astype(str).str.replace(r'\D','',regex=True)
o=o6.merge(pay,on=['d','jcd','race_no'])
def lk(s,c):
    s=s or ''
    for i in range(0,len(s)-8,9):
        if s[i:i+3]==c:
            v=s[i+3:i+9]; return int(v)/10 if v.isdigit() else None
o['odds']=[lk(s,c) for s,c in zip(o.s,o.c)]
r=o.amount/(o.odds*100)
P('== o6 vs payout',len(o),'odds found',o.odds.notna().mean(),'exact',((o.amount-o.odds*100).abs()<1).mean(),'within5%',((r-1).abs()<0.05).mean())
P(r.describe().to_string())
P(o[['d','jcd','race_no','c','amount','odds']].head(6).to_string())
P('o6 len',o6.s.fillna('').str.len().value_counts().head(5).to_dict())
# implied overround
def inv(s):
    s=s or ''; t=0
    for i in range(0,len(s)-8,9):
        v=s[i+3:i+9]
        if v.isdigit() and int(v)>0: t+=10/int(v)
    return t
P('o6 sum(1/odds) sample',pd.Series([inv(s) for s in o6.s.head(5000)]).describe().to_string())
P('DONE')
