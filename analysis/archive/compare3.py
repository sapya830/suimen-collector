import sqlite3,pandas as pd,collections
pd.set_option('display.width',250)
A=sqlite3.connect('file:/mnt/c/Users/saqya/suimen-collector/archive/pckyotei_2011_2025.db?mode=ro',uri=True)
S=sqlite3.connect('file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro',uri=True)
def P(*a): print(*a,flush=True)
f=lambda s:pd.to_numeric(s,errors='coerce')
for t in ['program_entry','before_entry','before_info','race_condition','result','payout']:
    P(t,S.execute(f"select min(x.race_date),max(x.race_date),count(distinct t.race_id) from {t} t join race x on x.id=t.race_id").fetchone())
sr=pd.read_sql("select id race_id,race_date,jcd,race_no from race where race_date>='2024' and race_date<'2026'",S); sr['d']=sr.race_date.str.replace('-','')
# exhibition: archive c3 vs suimen result.exhibition
c3=pd.read_sql("select kaisai_nen||kaisai_tsukihi d,kyoteijo_code,race_no,teiban,tenji_time from brd_c3 where kaisai_nen in ('2024','2025')",A)
c3['jcd']=f(c3.kyoteijo_code);c3['race_no']=f(c3.race_no);c3['lane']=f(c3.teiban)
rs=pd.read_sql("select r.race_id,r.lane,r.exhibition from result r join race x on x.id=r.race_id where x.race_date>='2024' and x.race_date<'2026'",S).merge(sr,on='race_id')
k=c3.merge(rs,on=['d','jcd','race_no','lane']); ok=f(k.tenji_time).gt(0)&k.exhibition.notna()
P('tenji c3 vs result.exhibition',((f(k.tenji_time)/100-k.exhibition).abs()<0.005)[ok].mean(),ok.sum())
# race_condition weather vs c2
c2=pd.read_sql("select kaisai_nen||kaisai_tsukihi d,kyoteijo_code,race_no,fusoku,hako from brd_c2 where kaisai_nen in ('2024','2025')",A)
c2['jcd']=f(c2.kyoteijo_code);c2['race_no']=f(c2.race_no)
r2=pd.read_sql("select kaisai_nen||kaisai_tsukihi d,kyoteijo_code,race_no,fusoku,hako from brd_r2 where kaisai_nen in ('2024','2025')",A)
r2['jcd']=f(r2.kyoteijo_code);r2['race_no']=f(r2.race_no)
rc=pd.read_sql("select c.race_id,c.wind_speed_m,c.wave_cm from race_condition c join race x on x.id=c.race_id where x.race_date>='2024' and x.race_date<'2026'",S).merge(sr,on='race_id')
for nm,src in [('c2(直前)',c2),('r2(結果)',r2)]:
    w=src.merge(rc,on=['d','jcd','race_no']); P(nm,'joined',len(w),'wind',(f(w.fusoku)==w.wind_speed_m).mean(),'wave',(f(w.hako)==w.wave_cm).mean())
# program fix
l3=pd.read_sql("select kaisai_nen||kaisai_tsukihi d,kyoteijo_code,race_no,teiban,zenkoku_ritsu_2,touchi_ritsu_1,motor_ritsu_2,boat_ritsu_2,boat_no,boat_henko from brd_l3 where kaisai_nen='2025'",A)
l3['jcd']=f(l3.kyoteijo_code);l3['race_no']=f(l3.race_no);l3['lane']=f(l3.teiban)
pe=pd.read_sql("select p.race_id,p.lane,p.nat_top2,p.loc_win,p.motor_top2,p.boat_no bno,p.boat_top2 from program_entry p join race x on x.id=p.race_id where x.race_date>='2025' and x.race_date<'2026'",S).merge(sr,on='race_id')
j=l3.merge(pe,on=['d','jcd','race_no','lane'])
P('nat2',((f(j.zenkoku_ritsu_2)/100-j.nat_top2).abs()<0.006).mean(),'motor2',((f(j.motor_ritsu_2)/100-j.motor_top2).abs()<0.006).mean(),'boat2',((f(j.boat_ritsu_2)/100-j.boat_top2).abs()<0.006).mean(),
  'locwin within0.3',((f(j.touchi_ritsu_1)/100-j.loc_win).abs()<0.3).mean())
bd=j[f(j.boat_no)!=j.bno]; P('boat_no diff',len(bd),'henko',collections.Counter(bd.boat_henko).most_common(3)); P(bd[['d','jcd','race_no','lane','boat_no','bno','boat_henko']].head(5).to_string())
# odds mismatch
o6=pd.read_sql("select kaisai_nen||kaisai_tsukihi d,kyoteijo_code,race_no,odds_sanrentan s from brd_o6 where kaisai_nen in ('2024','2025')",A)
o6['jcd']=f(o6.kyoteijo_code);o6['race_no']=f(o6.race_no)
pay=pd.read_sql("select p.race_id,p.combo,p.amount from payout p join race x on x.id=p.race_id where p.bet_type='3t' and x.race_date>='2024' and x.race_date<'2026'",S).merge(sr,on='race_id')
pay['c']=pay.combo.astype(str).str.replace(r'\D','',regex=True)
o=o6.merge(pay,on=['d','jcd','race_no'])
def lk(s,c):
    for i in range(0,len(s or '')-8,9):
        if s[i:i+3]==c:
            v=s[i+3:i+9]; return int(v)/10 if v.isdigit() else None
o['odds']=[lk(s,c) for s,c in zip(o.s,o.c)]
o['ex']=(o.amount-o.odds*100).abs()<1
P('exact by month',o.groupby(o.d.str[:6]).ex.mean().round(3).to_dict())
P('exact by jcd',o.groupby('jcd').ex.mean().round(3).to_dict())
mm=o[~o.ex]; P('mismatch races per race? multi-payout',pay.groupby('race_id').size().value_counts().to_dict())
P(mm[['d','jcd','race_no','c','amount','odds']].head(12).to_string())
# per-day all mismatch?
dd=o.groupby(['d','jcd']).ex.mean(); P('venue-days fully mismatched',(dd==0).sum(),'partial',((dd>0)&(dd<1)).sum(),'of',len(dd))
P('DONE')
