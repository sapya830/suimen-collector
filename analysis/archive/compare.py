import sqlite3,pandas as pd,json,re,collections
pd.set_option('display.width',250); pd.set_option('display.max_columns',40); pd.set_option('display.max_rows',200)
A=sqlite3.connect('file:/mnt/c/Users/saqya/suimen-collector/archive/pckyotei_2011_2025.db?mode=ro',uri=True)
S=sqlite3.connect('file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro',uri=True)
def P(*a): print(*a,flush=True)
Y=('2024','2025')
# ---- venue
P('== venue');
va=pd.read_sql('select kyoteijo_code,kyoteijo_name from apd_kyoteijo_master',A)
vs=pd.read_sql('select jcd,name from venue',S)
va['jcd']=va.kyoteijo_code.astype(str).str.strip().astype(int)
P(va.merge(vs,on='jcd',how='outer').to_string())
# ---- race keys
def norm_date(s): return re.sub(r'\D','',str(s))[:8]
sr=pd.read_sql("select id race_id,race_date,jcd,race_no,grade_class,close_at from race where race_date>='2024' and race_date<'2026'",S)
P('suimen race_date sample',sr.race_date.head(3).tolist())
sr['d']=sr.race_date.map(norm_date); sr['jcd']=sr.jcd.astype(int); sr['race_no']=sr.race_no.astype(int)
r3=pd.read_sql("select kaisai_nen,kaisai_tsukihi,kyoteijo_code,race_no,teiban,toroku_bango,chakujun,shinnyu_course,st,kigo,kimarite,race_time,data_kubun from brd_r3 where kaisai_nen in ('2024','2025')",A)
P('r3 rows',len(r3))
for c in ['kaisai_tsukihi','kyoteijo_code','race_no','teiban','chakujun','shinnyu_course','st','kigo','kimarite','data_kubun']:
    P(c, collections.Counter(map(repr,r3[c])).most_common(25))
r3['d']=r3.kaisai_nen.str.strip()+r3.kaisai_tsukihi.str.strip()
r3['jcd']=pd.to_numeric(r3.kyoteijo_code,errors='coerce'); r3['race_no_i']=pd.to_numeric(r3.race_no,errors='coerce')
r3['lane']=pd.to_numeric(r3.teiban,errors='coerce')
dup=r3.duplicated(['d','jcd','race_no_i','lane']).sum(); P('r3 dup boat rows',dup)
ar=r3[['d','jcd','race_no_i']].drop_duplicates().rename(columns={'race_no_i':'race_no'})
m=ar.merge(sr[['d','jcd','race_no','race_id']],on=['d','jcd','race_no'],how='outer',indicator=True)
m['ym']=m.d.str[:6]
P('== race match', m._merge.value_counts().to_dict())
P(pd.crosstab(m.ym,m._merge).to_string())
P('only-archive by jcd', m[m._merge=='left_only'].jcd.value_counts().head(10).to_dict())
P('only-suimen sample', m[m._merge=='right_only'].head(5).to_string())
# ---- boat level result
sres=pd.read_sql("select r.race_id,r.lane,r.rank,r.reg_no,r.entry_course,r.start_timing,r.race_time,r.kimarite from result r join race x on x.id=r.race_id where x.race_date>='2024' and x.race_date<'2026'",S)
P('suimen rank values',collections.Counter(map(repr,sres['rank'])).most_common(30))
P('suimen st sample',collections.Counter(map(repr,sres.start_timing)).most_common(15))
P('suimen kimarite',collections.Counter(map(repr,sres.kimarite)).most_common(15))
sres=sres.merge(sr[['race_id','d','jcd','race_no']],on='race_id')
b=r3.rename(columns={'race_no':'race_no_s'}).merge(sres,left_on=['d','jcd','race_no_i','lane'],right_on=['d','jcd','race_no','lane'],how='inner')
P('== boat joined',len(b))
def same(a,c): return (a==c)
b['reg_eq']=pd.to_numeric(b.toroku_bango,errors='coerce')==b.reg_no
b['ch']=b.chakujun.astype(str).str.strip(' 　')
b['rk']=b['rank'].astype(str).str.strip(' 　')
b['ch_n']=pd.to_numeric(b.ch.str.translate(str.maketrans('０１２３４５６７８９','0123456789')),errors='coerce')
b['rk_n']=pd.to_numeric(b.rk.str.translate(str.maketrans('０１２３４５６７８９','0123456789')),errors='coerce')
b['rank_eq']=b.ch_n==b.rk_n
b['course_eq']=pd.to_numeric(b.shinnyu_course,errors='coerce')==pd.to_numeric(b.entry_course,errors='coerce')
def stn(x):
    s=str(x).strip(' 　').replace('F','-').replace('L','')
    try: return round(float(s),2)
    except: return None
b['st_a']=b.st.map(stn); b['st_s']=b.start_timing.map(stn)
b['st_eq']=(b.st_a-b.st_s).abs()<0.005
P('reg_eq',b.reg_eq.mean(),'rank_eq(both numeric)',b.loc[b.ch_n.notna()&b.rk_n.notna(),'rank_eq'].mean(),
  'course_eq',b.course_eq.mean(),'st_eq(both)',b.loc[b.st_a.notna()&b.st_s.notna(),'st_eq'].mean())
P('== chakujun x rank (non-numeric any side)')
nn=b[b.ch_n.isna()|b.rk_n.isna()|~b.rank_eq]
P(pd.crosstab(nn.ch.map(repr),nn.rk.map(repr)).to_string())
P('st mismatch sample',b.loc[~b.st_eq,['st','kigo','start_timing']].head(15).to_string())
P('kimarite pairs',collections.Counter(zip(b.kimarite_x.map(repr),b.kimarite_y.map(repr))).most_common(20))
P('race_time sample',b[['race_time_x','race_time_y']].head(5).to_string())
b.groupby(b.d.str[:6])[['reg_eq','rank_eq','course_eq','st_eq']].mean().to_csv('/mnt/c/Users/saqya/suimen-collector/analysis/archive/cmp_monthly.csv')
P(b.groupby(b.d.str[:6])[['reg_eq','rank_eq','course_eq','st_eq']].mean().to_string())
# ---- program / before
l3=pd.read_sql("select kaisai_nen||kaisai_tsukihi d,kyoteijo_code,race_no,teiban,toroku_bango,kyubetsu,zenkoku_ritsu_1,motor_no,motor_ritsu_2,boat_no,f_kaisu,l_kaisu,avg_st,taiju from brd_l3 where kaisai_nen in ('2024','2025')",A)
for c in ['kyubetsu','zenkoku_ritsu_1','motor_ritsu_2','f_kaisu','avg_st','taiju']: P('l3',c,collections.Counter(map(repr,l3[c])).most_common(8))
l3['jcd']=pd.to_numeric(l3.kyoteijo_code,errors='coerce');l3['race_no']=pd.to_numeric(l3.race_no,errors='coerce');l3['lane']=pd.to_numeric(l3.teiban,errors='coerce')
pe=pd.read_sql("select p.race_id,p.lane,p.reg_no,p.grade,p.nat_win,p.motor_no,p.motor_top2,p.boat_no,p.weight from program_entry p join race x on x.id=p.race_id where x.race_date>='2024' and x.race_date<'2026'",S).merge(sr[['race_id','d','jcd','race_no']],on='race_id')
j=l3.merge(pe,on=['d','jcd','race_no','lane'])
P('== program joined',len(j),'of l3',len(l3),'pe',len(pe))
f=lambda s:pd.to_numeric(s,errors='coerce')
P('reg',(f(j.toroku_bango)==j.reg_no).mean(),'grade',(j.kyubetsu.str.strip()==j.grade.astype(str).str.strip()).mean(),
  'natwin',((f(j.zenkoku_ritsu_1)-j.nat_win).abs()<0.011).mean(),'natwin/100',((f(j.zenkoku_ritsu_1)/100-j.nat_win).abs()<0.011).mean(),
  'motor_no',(f(j.motor_no)==j.motor_no_y if 'motor_no_y' in j else 0).mean() if 'motor_no_y' in j else None)
P(j.head(3).to_string())
c3=pd.read_sql("select kaisai_nen||kaisai_tsukihi d,kyoteijo_code,race_no,teiban,taiju,tilt,tenji_time,tenji_shinnyu_course,tenji_st,propeller from brd_c3 where kaisai_nen in ('2024','2025')",A)
for c in ['taiju','tilt','tenji_time','tenji_st','tenji_shinnyu_course','propeller']: P('c3',c,collections.Counter(map(repr,c3[c])).most_common(8))
c3['jcd']=f(c3.kyoteijo_code);c3['race_no']=f(c3.race_no);c3['lane']=f(c3.teiban)
be=pd.read_sql("select b.race_id,b.lane,b.exhibition,b.tilt,b.weight_kg,b.ex_course,b.ex_st from before_entry b join race x on x.id=b.race_id where x.race_date>='2024' and x.race_date<'2026'",S).merge(sr[['race_id','d','jcd','race_no']],on='race_id')
k=c3.merge(be,on=['d','jcd','race_no','lane'])
P('== before joined',len(k),'c3',len(c3),'be',len(be))
P('tenji',((f(k.tenji_time)-k.exhibition).abs()<0.005).mean(),'tenji/100',((f(k.tenji_time)/100-k.exhibition).abs()<0.005).mean(),
  'tilt',((f(k.tilt)-k.tilt_y).abs()<0.01).mean() if 'tilt_y' in k else None,'excourse',(f(k.tenji_shinnyu_course)==k.ex_course).mean())
P(k.head(3).to_string())
P('DONE')
# ---- odds final check: archive o6 vs suimen payout 3t
o6=pd.read_sql("select kaisai_nen||kaisai_tsukihi d,kyoteijo_code,race_no,odds_sanrentan s from brd_o6 where kaisai_nen in ('2024','2025')",A)
o6['jcd']=f(o6.kyoteijo_code);o6['race_no']=f(o6.race_no)
pay=pd.read_sql("select p.race_id,p.combo,p.amount from payout p join race x on x.id=p.race_id where p.bet_type='3t' and x.race_date>='2024' and x.race_date<'2026'",S).merge(sr[['race_id','d','jcd','race_no']],on='race_id')
P('payout combo sample',pay.combo.head(3).tolist())
pay['c']=pay.combo.astype(str).str.replace(r'\D','',regex=True)
o=o6.merge(pay,on=['d','jcd','race_no'])
def lk(r):
    s=r.s or ''
    for i in range(0,len(s)-8,9):
        if s[i:i+3]==r.c:
            v=s[i+3:i+9]
            return int(v)/10 if v.isdigit() else None
    return None
o['odds']=o.apply(lk,axis=1)
o['ratio']=o.amount/(o.odds*100)
P('== o6 vs payout', len(o), 'odds found',o.odds.notna().mean())
P('exact (payout==odds*100)',((o.amount-o.odds*100).abs()<1).mean(),'within 5%',((o.ratio-1).abs()<0.05).mean())
P(o.ratio.describe().to_string())
P(o[['d','jcd','race_no','c','amount','odds']].head(8).to_string())
# lengths / missing odds encoding
L=o6.s.fillna('').str.len(); P('o6 len',L.value_counts().head(5).to_dict())
allv=collections.Counter()
for s in o6.s.head(3000).fillna(''):
    for i in range(0,len(s)-8,9): 
        v=s[i+3:i+9]
        if not v.isdigit() or int(v)==0: allv[v]+=1
P('o6 odd values',allv.most_common(10))
P('DONE2')
