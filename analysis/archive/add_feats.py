"""features_base.db に tide / racer_period を追加。アーカイブは読み取り専用。"""
import sqlite3,numpy as np,pandas as pd
ROOT='/mnt/c/Users/saqya/suimen-collector/'
A=sqlite3.connect('file:'+ROOT+'archive/pckyotei_2011_2025.db?mode=ro',uri=True)
O=sqlite3.connect(ROOT+'archive/features_base.db')
f=lambda s:pd.to_numeric(s,errors='coerce')
def P(*a): print(*a,flush=True)
# ---------- tide
vm=pd.read_sql("select kyoteijo_code,chiten_code from apd_kyoteijo_master where chiten_code is not null and trim(chiten_code)<>''",A)
vm['jcd']=f(vm.kyoteijo_code).astype(int); vmap=dict(zip(vm.jcd,vm.chiten_code.str.strip()))
P('tide venues',vmap)
th=pd.read_sql("select kaisai_nen||kaisai_tsukihi d,chiten_code c,data_kubun k,jikoku j,choi v from apd_choihyo",A)
th['d']=f(th.d).astype(int); th['c']=th.c.str.strip(); th['m']=f(th.j.str[:2])*60+f(th.j.str[2:])
hr=th[th.k=='0']; ev=th[th.k!='0']
R=pd.read_sql("select race_key,d,jcd,shimekiri from races",O)
R=R[R.jcd.isin(vmap)].copy(); R['c']=R.jcd.map(vmap); R['m']=f(R.shimekiri.str[:2])*60+f(R.shimekiri.str[2:])
R=R.dropna(subset=['m'])
H={}
for (d,c),g in hr.groupby(['d','c']): H[(d,c)]=g.sort_values('m')[['m','v']].to_numpy()
E={}
for (d,c),g in ev.groupby(['d','c']): E[(d,c)]=g[['m','v','k']].to_numpy()
out=[]
for rk,d,c,m in zip(R.race_key,R.d,R.c,R.m):
    h=H.get((d,c))
    if h is None or len(h)<24: continue
    lv=float(np.interp(m,h[:,0],h[:,1])); sl=float(np.interp(m+30,h[:,0],h[:,1])-np.interp(m-30,h[:,0],h[:,1]))
    rng=float(h[:,1].max()-h[:,1].min())
    e=E.get((d,c)); th_=tl=np.nan
    if e is not None:
        hi=e[e[:,2]=='2']; lo=e[e[:,2]=='1']
        if len(hi): th_=float((hi[:,0]-m)[np.argmin(np.abs(hi[:,0]-m))])
        if len(lo): tl=float((lo[:,0]-m)[np.argmin(np.abs(lo[:,0]-m))])
    out.append((rk,c,lv,sl,rng,th_,tl))
T=pd.DataFrame(out,columns=['race_key','chiten','tide_cm','tide_slope','tide_range','min_to_high','min_to_low'])
O.execute('drop table if exists tide'); T.to_sql('tide',O,index=False); O.execute('create unique index ix_t on tide(race_key)'); O.commit()
P('tide rows',len(T)); P(T.describe().round(1).to_string())
# ---------- racer_period
K=pd.read_sql("select * from brd_ki",A)
o=pd.DataFrame({'reg':f(K.toroku_bango),'apply_year':f(K.kaisai_nen),'half':f(K.ki),'sex':f(K.seibetsu_code),'k_grade':K.kyubetsu.str.strip(),
   'k_win':f(K.ritsu_1)/100,'k_top2':f(K.ritsu_2)/10,'k_starts':f(K.shusso_kaisu),'k_avg_st':f(K.avg_st)/100,'k_index':f(K.noryoku_shisu_konki)/100,
   'k_yusho':f(K.yusho_kaisu),'k_l0':f(K.l0_kaisu),'k_k0':f(K.k0_kaisu),'k_height':f(K.shincho),'k_ki':f(K.yosei_ki)})
fs=0
for c in range(1,7):
    n=f(K[f'course{c}_shinnyu_kaisu']); o[f'c{c}_n']=n
    o[f'c{c}_win']=f(K[f'course{c}_chakukaisu_1'])/n.replace(0,np.nan)
    o[f'c{c}_top3']=(f(K[f'course{c}_chakukaisu_1'])+f(K[f'course{c}_chakukaisu_2'])+f(K[f'course{c}_chakukaisu_3']))/n.replace(0,np.nan)
    o[f'c{c}_st']=f(K[f'course{c}_avg_st'])/100
    o[f'c{c}_start_rank']=f(K[f'course{c}_avg_start_juni'])/100
    fs=fs+f(K[f'course{c}_f_kaisu']).fillna(0)
o['k_f']=fs
o=o.dropna(subset=['reg']).drop_duplicates(['reg','apply_year','half'])
O.execute('drop table if exists racer_period'); o.to_sql('racer_period',O,index=False); O.execute('create unique index ix_rp on racer_period(reg,apply_year,half)'); O.commit()
P('racer_period',len(o)); P(o.describe().T[['mean','min','max']].round(2).to_string())
O.execute("insert into meta values('racer_period','brd_ki; join on race date: apply_year=year, half=1 if month<=6 else 2 (period computed before application -> no leak)')")
O.execute("insert into meta values('tide','apd_choihyo (predicted tide table), interpolated at shimekiri time; slope=cm per hour around; min_to_high/low signed minutes to nearest event')")
O.commit(); P('DONE')
