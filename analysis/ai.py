import sqlite3,sys,pandas as pd,numpy as np
c=sqlite3.connect("file:"+sys.argv[1]+"?mode=ro",uri=True,timeout=60)
f=pd.read_sql("select f.*,r.jcd,v.name venue,r.race_no,r.grade_class,rc.wind_speed_m,rc.wave_cm from forecast f join race r on r.id=f.race_id left join venue v on v.jcd=r.jcd left join race_condition rc on rc.race_id=f.race_id where f.matched_at is not null",c)
pay=pd.read_sql("select race_id,combo,amount from payout where bet_type='2t'",c)
pay=pay[pay.combo.notna()&pay.combo.str.match(r'^[1-6]-')]; pay['head']=pay.combo.str[0].astype(int)
f=f.merge(pay.groupby(['race_id','head']).amount.sum().rename('p2').reset_index(),left_on=['race_id','top1_lane'],right_on=['race_id','head'],how='left')
f['r3']=np.where(f.hit_combo==1,f.payout,0)/100.0
f['r2']=f.p2.fillna(0)/500.0
f['month']=f.made_at.str[:7]
f['pbin']=pd.cut(f.top1_prob,[0,.4,.5,.6,.7,.8,1])
f['cbin']=pd.cut(f.top_combo_prob,[0,.05,.1,.15,.2,.3,1])
f['lane']=f.top1_lane.astype(str)
pd.set_option('display.width',200)
print("全体 n=",len(f),"3t本命1点ROI",round(f.r3.mean(),3),"2t本命流しROI",round(f.r2.mean(),3))
for s in ['month','lane','pbin','cbin','venue']:
    t=f.groupby(s,observed=True).agg(n=('r3','size'),hit=('is_win','mean'),roi3t=('r3','mean'),roi2t=('r2','mean')).round(3)
    t=t[t.n>=150]
    print("--",s); print(t.sort_values('roi3t',ascending=False).to_string() if s=='venue' else t.to_string())
