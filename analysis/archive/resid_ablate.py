import numpy as np,lightgbm as lgb,gc
OD='/mnt/c/Users/saqya/suimen-collector/analysis/archive/resid_data/'
def P(*a): print(*a,flush=True)
FEAT=open(OD+'feat.txt').read().split('\n')
Z={k:[] for k in ['X','y','d','ok','OW','PW','QW','O3','P3']}
for yy in range(2017,2024):
    z=np.load(OD+f'y{yy}.npz')
    for k in Z: Z[k].append(z[k])
Z={k:np.concatenate(v) for k,v in Z.items()}
X,y,d,ok,OW,PW,QW,O3,P3=[Z[k] for k in ['X','y','d','ok','OW','PW','QW','O3','P3']]; del Z
N=len(d); per=np.where(d<20220101,0,1); perb=np.repeat(per,6); okb=np.repeat(ok,6)
init=X[:,FEAT.index('logit_q')].astype('float64')
G0=['lane','jcd','race_no']
G1=['g','age','weight','f_cnt','l_cnt','avg_st','nat_win','nat2','loc_win','loc2','motor2','boat2','nat_win_rel','motor2_rel','avg_st_rel']
G2=['sex','k_win','k_top2','k_starts','k_avg_st','k_index','k_f','k_l0','cc_win','cc_top3','cc_st','cc_n','cc_start_rank','lane_cc_win','k_win_rel','cc_win_rel','women']
G3=['course','course_move','chosei','tilt','tenji_time','propeller','parts_cnt','tenji_st','tenji_st_abs','tenji_F','tenji_time_rel','tenji_st_rel','tenji_rank']
G4=['kyori','nichime','grade_code','pre_wind','pre_wind_dir','pre_wave','pre_tenki','tide_cm','tide_slope','tide_range','min_to_high','min_to_low','mei','a1cnt']
win=np.argmax(PW>0,1); m=ok&(per==1)
def run(name,cols):
    idx=[FEAT.index(c) for c in cols]
    tr=okb&(perb==0)
    ds=lgb.Dataset(X[tr][:,idx],y[tr],init_score=init[tr],feature_name=cols,categorical_feature=['jcd'] if 'jcd' in cols else [])
    b=lgb.train(dict(objective='binary',learning_rate=0.1,num_leaves=31,min_data_in_leaf=1000,feature_fraction=0.8,verbose=-1,num_threads=4,max_bin=63),ds,300)
    raw=b.predict(X[:,idx],raw_score=True)+init; p=1/(1+np.exp(-raw)); p=p.reshape(N,6); p/=p.sum(1,keepdims=True)
    ll=-np.log(np.clip(p[m][np.arange(m.sum()),win[m]],1e-9,1)).mean()
    llq=-np.log(QW[m][np.arange(m.sum()),win[m]]).mean()
    ev=p[m]*OW[m]; s=(OW[m]>=1.5)&(OW[m]<30)&(ev>=1.0); roi=PW[m][s].sum()/100/s.sum()
    s2=(OW[m]>=1.5)&(OW[m]<30)&(ev>=1.2); roi2=PW[m][s2].sum()/100/s2.sum()
    P(f'{name}: ll_mkt={llq:.4f} ll={ll:.4f} winROI(EV>=1)={roi:.3f} n={s.sum()} (EV>=1.2)={roi2:.3f} n={s2.sum()}')
run('G0 lane/jcd',G0)
run('G0+G1 出走表',G0+G1)
run('G0+G2 期別',G0+G2)
run('G0+G3 展示',G0+G3)
run('G0+G4 気象潮位',G0+G4)
run('ALL',G0+G1+G2+G3+G4)
run('ALL-G3',G0+G1+G2+G4)
run('ALL-G2',G0+G1+G3+G4)
P('DONE')
