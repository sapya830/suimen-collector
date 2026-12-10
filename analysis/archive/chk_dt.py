import pandas as pd,sqlite3,numpy as np
S=sqlite3.connect('file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro',uri=True)
R=pd.read_sql("select id race_id,race_date,close_at from race where race_date>='2026-11-01'",S)
o=pd.read_sql("select race_id,bet_type,fetched_at from odds_ts where race_id in (select id from race where race_date>='2026-11-01') and combo in ('1','1-2-3')",S)
R['close']=pd.to_datetime(R.race_date+' '+R.close_at).dt.tz_localize('Asia/Tokyo').dt.tz_convert('UTC')
o['t']=pd.to_datetime(o.fetched_at,utc=True,format='ISO8601'); o=o.merge(R,on='race_id'); o['dt']=(o.close-o.t).dt.total_seconds()
for bt,g in o.groupby('bet_type'):
    print(bt,len(g),'snaps/race',round(len(g)/g.race_id.nunique(),1),'dt quantiles(s before close)',np.quantile(g.dt,[0,0.1,0.25,0.5,0.75,0.9,1]).round(0))
print(o[o.bet_type=='win'].groupby('race_id').dt.max().describe())
