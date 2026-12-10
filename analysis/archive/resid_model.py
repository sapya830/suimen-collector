"""市場確率(確定単勝オッズ)を初期値にした残差モデル（1着）。
学習 2017-03〜2021 / 調整 2022-2023（早期終了・閾値選び）/ 検証 2024-01〜2025-11（再学習 ≤2023, 同じ反復数）。"""
import sqlite3,numpy as np,pandas as pd,lightgbm as lgb,json,sys
ROOT='/mnt/c/Users/saqya/suimen-collector/'; OUT=ROOT+'analysis/archive/resid_'
C=sqlite3.connect('file:'+ROOT+'archive/features_base.db?mode=ro',uri=True)
def P(*a): print(*a,flush=True)
R=pd.read_sql("""select r.race_key,r.d,r.jcd,r.race_no,r.race_mei,r.kyori,r.nichime,r.grade_code,r.grade_mix,r.pre_wind,r.pre_wind_dir,r.pre_wave,r.pre_tenki,
 t.tide_cm,t.tide_slope,t.tide_range,t.min_to_high,t.min_to_low
 from races r join odds o using(race_key) left join tide t using(race_key) where r.valid=1 and r.d>=20170301 and r.d<20251201""",C)
bad=pd.read_sql("select distinct race_key from boats where status in ('F','L','K','X','N')",C).race_key
R=R[~R.race_key.isin(bad)].reset_index(drop=True); P('races',len(R))
COLS="race_key,lane,reg,grade,age,weight,f_cnt,l_cnt,avg_st,nat_win,nat2,loc_win,loc2,motor2,boat2,chosei,tilt,tenji_time,propeller,parts_cnt,tenji_course,tenji_st,rank"
keep=set(R.race_key.tolist()); parts=[]
for yy in range(2017,2026):
    b=pd.read_sql(f"select {COLS} from boats where race_key>={yy}00000000 and race_key<{yy+1}00000000",C)
    b=b[b.race_key.isin(keep)]
    for c in b.columns:
        if c not in ('race_key','grade','reg'): b[c]=b[c].astype('float32')
    parts.append(b); P('boats',yy,len(b))
B=pd.concat(parts,ignore_index=True); del parts
cnt=B.groupby('race_key').lane.transform('size'); B=B[cnt==6].sort_values(['race_key','lane']).reset_index(drop=True)
R=R[R.race_key.isin(B.race_key)].sort_values('race_key').reset_index(drop=True)
N=len(R); assert len(B)==6*N; P('races6',N)
# odds / payout
pos={k:i for i,k in enumerate(R.race_key)}
OW=np.full((N,6),np.nan,'float32'); O3=np.full((N,120),np.nan,'float32')
for k,w,a in C.execute("select race_key,owin,o3t from odds where race_key>=201703010000"):
    i=pos.get(k)
    if i is not None: OW[i]=np.frombuffer(w,'float32'); O3[i]=np.frombuffer(a,'float32')
COMBO3=[(a,b,c) for a in range(6) for b in range(6) for c in range(6) if len({a,b,c})==3]
cidx={(a+1)*100+(b+1)*10+c+1:j for j,(a,b,c) in enumerate(COMBO3)}
PW=np.zeros((N,6),'float32'); P3=np.zeros((N,120),'float32')
for k,bt,c,a in C.execute("select race_key,bet_type,combo,amount from payout where race_key>=201703010000 and bet_type in ('win','3t')"):
    i=pos.get(k)
    if i is None: continue
    if bt=='win' and 1<=c<=6: PW[i,c-1]=a
    elif bt=='3t' and c in cidx: P3[i,cidx[c]]=a
ok=np.isfinite(OW).all(1)&(PW.sum(1)>0)&(P3.sum(1)>0)
P('ok races',ok.sum())
inv=1/OW; QW=(inv/inv.sum(1,keepdims=True)).astype('float64'); del inv
# features
rp=pd.read_sql("select * from racer_period where apply_year>=2017",C)
for c in rp.columns:
    if c not in ('reg','apply_year','half','k_grade'): rp[c]=rp[c].astype('float32')
rp=rp.drop(columns=['k_grade','k_yusho','k_k0','k_height','k_ki'])
B['reg']=pd.to_numeric(B.reg,errors='coerce'); B['d']=B.race_key//10000; B['apply_year']=B.d//10000; B['half']=np.where((B.d//100)%100<=6,1,2)
B=B.merge(rp,on=['reg','apply_year','half'],how='left').sort_values(['race_key','lane']).reset_index(drop=True)
B['course']=B.tenji_course.fillna(B.lane).clip(1,6).astype(int)
for s in ['win','top3','st','n','start_rank']:
    B['cc_'+s]=np.choose(B.course.values-1,[B[f'c{c}_{s}'].values for c in range(1,7)])
B['lane_cc_win']=np.choose(B.lane.values.astype(int)-1,[B[f'c{c}_win'].values for c in range(1,7)])
G={'A1':4,'A2':3,'B1':2,'B2':1}; B['g']=B.grade.map(G)
g=B.groupby('race_key')
for c in ['tenji_time','nat_win','motor2','k_win','tenji_st','cc_win','avg_st']:
    B[c+'_rel']=B[c]-g[c].transform('mean')
B['tenji_rank']=g.tenji_time.rank(method='min')
B['tenji_st_abs']=B.tenji_st.abs(); B['tenji_F']=(B.tenji_st<0).astype(float)
B['women']=g.sex.transform(lambda s:(s==2).sum())
B['course_move']=B.course-B.lane
Rr=R.loc[R.index.repeat(6)].reset_index(drop=True)
mei=Rr.race_mei.fillna('')
Rr['mei']=np.select([mei.str.contains('優勝'),mei.str.contains('準優'),mei.str.contains('選抜|特選|ドリーム'),mei.str.contains('予選')],[3,2,1,0],-1)
Rr['a1cnt']=Rr.grade_mix.fillna('').str.count('A1')
for c in ['jcd','race_no','kyori','nichime','grade_code','pre_wind','pre_wind_dir','pre_wave','pre_tenki','tide_cm','tide_slope','tide_range','min_to_high','min_to_low','mei','a1cnt']:
    B[c]=Rr[c].values
q=QW.reshape(-1); B['logit_q']=np.log(q/(1-q)); B['qw']=q
FEAT=['lane','course','course_move','g','age','weight','f_cnt','l_cnt','avg_st','nat_win','nat2','loc_win','loc2','motor2','boat2','chosei','tilt','tenji_time','propeller','parts_cnt','tenji_st','tenji_st_abs','tenji_F',
 'sex','k_win','k_top2','k_starts','k_avg_st','k_index','k_f','k_l0','cc_win','cc_top3','cc_st','cc_n','cc_start_rank','lane_cc_win',
 'tenji_time_rel','nat_win_rel','motor2_rel','k_win_rel','tenji_st_rel','cc_win_rel','avg_st_rel','tenji_rank','women',
 'jcd','race_no','kyori','nichime','grade_code','pre_wind','pre_wind_dir','pre_wave','pre_tenki','tide_cm','tide_slope','tide_range','min_to_high','min_to_low','mei','a1cnt','logit_q']
X=B[FEAT].astype('float32'); B=B[['race_key','lane','logit_q','rank']]; import gc; gc.collect(); y=(B['rank']==1).astype(int).values
d=R.d.values; okb=np.repeat(ok,6)
per=np.where(d<20220101,'train',np.where(d<20240101,'tune','valid')); perb=np.repeat(per,6)
def ds(m): return lgb.Dataset(X[m],y[m],init_score=B.logit_q.values[m],categorical_feature=['jcd'],free_raw_data=False)
prm=dict(objective='binary',learning_rate=0.03,num_leaves=31,min_data_in_leaf=1000,feature_fraction=0.7,bagging_fraction=0.8,bagging_freq=1,lambda_l2=10,verbose=-1,num_threads=4)
mtr=okb&(perb=='train'); mtu=okb&(perb=='tune'); mva=okb&(perb=='valid')
bst=lgb.train(prm,ds(mtr),2000,valid_sets=[ds(mtu)],callbacks=[lgb.early_stopping(100),lgb.log_evaluation(100)])
bi=bst.best_iteration; P('best_iter',bi)
def pred(model,m):
    raw=model.predict(X,raw_score=True)+B.logit_q.values
    p=1/(1+np.exp(-raw)); p=p.reshape(N,6); return p/p.sum(1,keepdims=True)
PA=pred(bst,None)
bst2=lgb.train(prm,ds(okb&(perb!='valid')),bi)
PB=pred(bst2,None)
imp=pd.Series(bst2.feature_importance('gain'),index=FEAT).sort_values(ascending=False); P(imp.head(30).round(0).to_string()); imp.to_csv(OUT+'importance.csv')
bst2.save_model(OUT+'model.txt')
win=np.argmax(PW>0,1)
def ll(p,m): return float(-np.log(np.clip(p[m,][np.arange(m.sum()),win[m]],1e-9,1)).mean())
res={}
for nm,m in [('tune',ok&(per=='tune')),('valid',ok&(per=='valid'))]:
    res[nm]={'races':int(m.sum()),'ll_market':ll(QW,m),'ll_modelA':ll(PA,m),'ll_modelB':ll(PB,m)}
P(json.dumps(res,ensure_ascii=False))
# harville
def harv(p):
    out=np.empty((p.shape[0],120),'float32')
    for j,(a,b,c) in enumerate(COMBO3):
        out[:,j]=p[:,a]*p[:,b]/(1-p[:,a])*p[:,c]/(1-p[:,a]-p[:,b])
    return out
Q3=np.where(np.isfinite(O3),1/O3,0); Q3=Q3/Q3.sum(1,keepdims=True)
HQ=harv(QW)
rows=[]
for mname,PM,peri in [('A(≤2021)','A','tune'),('A(≤2021)','A','valid'),('B(≤2023)','B','valid')]:
    PMM=PA if PM=='A' else PB
    m=ok&(per==peri)
    # win
    ev=PMM*OW
    for lo,hi in [(1.5,3),(3,5),(5,10),(10,30),(1.5,30)]:
        for th in [1.0,1.05,1.1,1.2,1.3]:
            s=m[:,None]&(OW>=lo)&(OW<hi)&(ev>=th); n=int(s.sum())
            if n: r=PW[s]/100; rows.append((mname,peri,'win',f'{lo}-{hi}',th,n,float(r.mean()),float(r.std()/np.sqrt(n))))
    P3M=Q3*harv(PMM)/np.maximum(HQ,1e-9); P3M=P3M/P3M.sum(1,keepdims=True)
    ev3=P3M*O3
    for lo,hi in [(3,10),(10,30),(3,30),(30,100)]:
        for th in [1.0,1.05,1.1,1.2,1.3,1.5]:
            s=m[:,None]&(O3>=lo)&(O3<hi)&(ev3>=th); n=int(s.sum())
            if n: r=P3[s]/100; rows.append((mname,peri,'3t',f'{lo}-{hi}',th,n,float(r.mean()),float(r.std()/np.sqrt(n))))
T=pd.DataFrame(rows,columns=['model','period','bet','band','ev_th','bets','roi','se']); T.to_csv(OUT+'ev.csv',index=False)
pd.set_option('display.width',200); pd.set_option('display.max_rows',300)
P(T.round(3).to_string())
json.dump(res,open(OUT+'metrics.json','w'))
np.savez_compressed(OUT+'preds.npz',race_key=R.race_key.values,PA=PA.astype('float32'),PB=PB.astype('float32'),QW=QW.astype('float32'))
P('DONE')
