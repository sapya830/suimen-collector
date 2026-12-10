"""残差モデル用の特徴量を年ごとに作り analysis/archive/resid_data/ に保存（float32）。"""
import sqlite3,numpy as np,pandas as pd,os,gc
ROOT='/mnt/c/Users/saqya/suimen-collector/'; OD=ROOT+'analysis/archive/resid_data/'; os.makedirs(OD,exist_ok=True)
import os
C=sqlite3.connect('file:'+os.path.expanduser('~/fb/features_base.db')+'?mode=ro',uri=True)
def P(*a): print(*a,flush=True)
FEAT=['lane','course','course_move','g','age','weight','f_cnt','l_cnt','avg_st','nat_win','nat2','loc_win','loc2','motor2','boat2','chosei','tilt','tenji_time','propeller','parts_cnt','tenji_st','tenji_st_abs','tenji_F',
 'sex','k_win','k_top2','k_starts','k_avg_st','k_index','k_f','k_l0','cc_win','cc_top3','cc_st','cc_n','cc_start_rank','lane_cc_win',
 'tenji_time_rel','nat_win_rel','motor2_rel','k_win_rel','tenji_st_rel','cc_win_rel','avg_st_rel','tenji_rank','women',
 'jcd','race_no','kyori','nichime','grade_code','pre_wind','pre_wind_dir','pre_wave','pre_tenki','tide_cm','tide_slope','tide_range','min_to_high','min_to_low','mei','a1cnt','logit_q']
open(OD+'feat.txt','w').write('\n'.join(FEAT))
COMBO3=[(a,b,c) for a in range(6) for b in range(6) for c in range(6) if len({a,b,c})==3]
cidx={(a+1)*100+(b+1)*10+c+1:j for j,(a,b,c) in enumerate(COMBO3)}
bad=set(pd.read_sql("select distinct race_key from boats where status in ('F','L','K','X','N') and race_key>=201703010000",C).race_key)
COLS="race_key,lane,reg,grade,age,weight,f_cnt,l_cnt,avg_st,nat_win,nat2,loc_win,loc2,motor2,boat2,chosei,tilt,tenji_time,propeller,parts_cnt,tenji_course,tenji_st,rank"
for yy in range(2017,2026):
    lo,hi=(max(yy*10000+101,20170301),min((yy+1)*10000,20251201))
    R=pd.read_sql(f"""select r.race_key,r.d,r.jcd,r.race_no,r.race_mei,r.kyori,r.nichime,r.grade_code,r.grade_mix,r.pre_wind,r.pre_wind_dir,r.pre_wave,r.pre_tenki,
     t.tide_cm,t.tide_slope,t.tide_range,t.min_to_high,t.min_to_low from races r left join tide t using(race_key) where r.valid=1 and r.d>={lo} and r.d<{hi}""",C)
    R=R[~R.race_key.isin(bad)]
    B=pd.read_sql(f"select {COLS} from boats where race_key>={lo}0000 and race_key<{hi}0000",C)
    B=B[B.race_key.isin(set(R.race_key))]
    n6=B.groupby('race_key').lane.transform('size'); B=B[n6==6]
    R=R[R.race_key.isin(set(B.race_key))].sort_values('race_key').reset_index(drop=True)
    pos={k:i for i,k in enumerate(R.race_key)}; N=len(R)
    OW=np.full((N,6),np.nan,'float32'); O3=np.full((N,120),np.nan,'float32'); PW=np.zeros((N,6),'float32'); P3=np.zeros((N,120),'float32')
    for k,w,a in C.execute(f"select race_key,owin,o3t from odds where race_key>={lo}0000 and race_key<{hi}0000"):
        i=pos.get(k)
        if i is not None: OW[i]=np.frombuffer(w,'float32'); O3[i]=np.frombuffer(a,'float32')
    for k,bt,c,a in C.execute(f"select race_key,bet_type,combo,amount from payout where race_key>={lo}0000 and race_key<{hi}0000 and bet_type in ('win','3t')"):
        i=pos.get(k)
        if i is None: continue
        if bt=='win' and 1<=c<=6: PW[i,c-1]=a
        elif bt=='3t' and c in cidx: P3[i,cidx[c]]=a
    ok=np.isfinite(OW).all(1)&(PW.sum(1)>0)&(P3.sum(1)>0)
    QW=np.where(np.isfinite(OW),1/OW,np.nan); QW=QW/QW.sum(1,keepdims=True)
    rp=pd.read_sql(f"select * from racer_period where apply_year={yy}",C).drop(columns=['k_grade','k_yusho','k_k0','k_height','k_ki','apply_year'])
    B=B.copy(); B['half']=np.where((B.race_key//1000000)%100<=6,1,2)
    B=B.merge(rp,on=['reg','half'],how='left').sort_values(['race_key','lane']).reset_index(drop=True)
    assert len(B)==6*N
    lane=B.lane.values.astype(int)
    B['course']=B.tenji_course.fillna(B.lane).clip(1,6).astype(int); cv=B.course.values
    for s in ['win','top3','st','n','start_rank']:
        M=np.stack([B[f'c{c}_{s}'].values for c in range(1,7)],1).astype('float64')
        B['cc_'+s]=M[np.arange(len(B)),cv-1]
        if s=='win': B['lane_cc_win']=M[np.arange(len(B)),lane-1]
    B=B.drop(columns=[f'c{c}_{s}' for c in range(1,7) for s in ['win','top3','st','n','start_rank']])
    B['g']=B.grade.map({'A1':4,'A2':3,'B1':2,'B2':1})
    g=B.groupby('race_key')
    for c in ['tenji_time','nat_win','motor2','k_win','tenji_st','cc_win','avg_st']:
        B[c+'_rel']=B[c]-g[c].transform('mean')
    B['tenji_rank']=g.tenji_time.rank(method='min')
    B['tenji_st_abs']=B.tenji_st.abs(); B['tenji_F']=(B.tenji_st<0).astype(float)
    B['women']=(B.sex==2).groupby(B.race_key).transform('sum')
    B['course_move']=B.course-B.lane
    mei=R.race_mei.fillna('')
    R['mei']=np.select([mei.str.contains('優勝'),mei.str.contains('準優'),mei.str.contains('選抜|特選|ドリーム'),mei.str.contains('予選')],[3,2,1,0],-1)
    R['a1cnt']=R.grade_mix.fillna('').str.count('A1')
    for c in ['jcd','race_no','kyori','nichime','grade_code','pre_wind','pre_wind_dir','pre_wave','pre_tenki','tide_cm','tide_slope','tide_range','min_to_high','min_to_low','mei','a1cnt']:
        B[c]=np.repeat(R[c].values.astype('float64'),6)
    q=QW.reshape(-1); B['logit_q']=np.log(q/(1-q))
    X=B[FEAT].to_numpy(dtype='float32'); y=(B['rank']==1).to_numpy().astype('int8')
    np.savez(OD+f'y{yy}.npz',X=X,y=y,race_key=R.race_key.values,d=R.d.values,ok=ok,OW=OW,PW=PW,O3=O3,P3=P3,QW=QW.astype('float32'))
    P(yy,N,int(ok.sum())); del B,R,X; gc.collect()
P('DONE')
