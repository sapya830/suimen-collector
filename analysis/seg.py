import sqlite3, pandas as pd, numpy as np, sys
c=sqlite3.connect("file:"+sys.argv[1]+"?mode=ro",uri=True,timeout=60)
race=pd.read_sql("select r.id race_id,r.race_date,r.jcd,v.name venue,r.race_no,r.grade_class from race r left join venue v on v.jcd=r.jcd",c)
pe=pd.read_sql("select race_id,lane,grade,nat_win,motor_top2 from program_entry",c)
cond=pd.read_sql("select race_id,wind_dir,wind_speed_m,wave_cm from race_condition",c)
pay=pd.read_sql("select race_id,bet_type,combo,amount from payout where bet_type in ('2t','3t')",c)
race.to_pickle("race.pkl");pe.to_pickle("pe.pkl");cond.to_pickle("cond.pkl");pay.to_pickle("pay.pkl")
print(len(race),len(pe),len(cond),len(pay))
