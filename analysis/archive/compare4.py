import sqlite3,pandas as pd
A=sqlite3.connect('file:/mnt/c/Users/saqya/suimen-collector/archive/pckyotei_2011_2025.db?mode=ro',uri=True)
S=sqlite3.connect('file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro',uri=True)
def P(*a): print(*a,flush=True)
f=lambda s:pd.to_numeric(s,errors='coerce')
sr=pd.read_sql("select id race_id,race_date,jcd,race_no from race where race_date>='2024' and race_date<'2025-12'",S); sr['d']=sr.race_date.str.replace('-','')
o6=pd.read_sql("select kaisai_nen||kaisai_tsukihi d,kyoteijo_code,race_no,odds_sanrentan s from brd_o6 where kaisai_nen in ('2024','2025')",A)
o6['jcd']=f(o6.kyoteijo_code);o6['race_no']=f(o6.race_no)
pay=pd.read_sql("select p.race_id,p.combo,p.amount from payout p join race x on x.id=p.race_id where p.bet_type='3t' and x.race_date>='2024' and x.race_date<'2025-12'",S).merge(sr,on='race_id')
pay['c']=pay.combo.astype(str).str.replace(r'\D','',regex=True)
o=o6.merge(pay,on=['d','jcd','race_no'])
def raw(s,c):
    for i in range(0,len(s or '')-8,9):
        if s[i:i+3]==c: return s[i+3:i+9]
o['raw']=[raw(s,c) for s,c in zip(o.s,o.c)]
o['r']=f(o.raw)
o['ex10']=(o.amount-o.r*10).abs()<1
o['ex100']=(o.amount-o.r*100).abs()<1
P('n',len(o),'match raw/10',o.ex10.mean(),'match raw-as-integer',o.ex100.mean(),'either',(o.ex10|o.ex100).mean())
P('amount>=100000: raw/10',o[o.amount>=100000].ex10.mean(),'int',o[o.amount>=100000].ex100.mean(), 'n',(o.amount>=100000).sum())
P('raw-as-int matches: raw range',o[o.ex100].r.describe().to_string())
mm=o[~(o.ex10|o.ex100)]
P('true mismatch',len(mm),len(mm)/len(o)); P((mm.amount/(mm.r*10)).describe().to_string())
# max raw over all
allr=[]
for s in o6.s.head(20000):
    for i in range(0,len(s or '')-8,9):
        v=s[i+3:i+9]
        if v.isdigit(): allr.append(int(v))
allr=pd.Series(allr); P('raw dist',allr.describe().to_string(),'>=9999',(allr>=9999).mean(),'between 1000-9998',((allr>=1000)&(allr<9999)).mean())
P('DONE')
