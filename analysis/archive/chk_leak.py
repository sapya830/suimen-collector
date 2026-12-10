import sqlite3,os
C=sqlite3.connect('file:'+os.path.expanduser('~/fb/features_base.db')+'?mode=ro',uri=True)
print('archive tenji_course==course',C.execute("select avg(tenji_course=course),count(*) from boats where race_key>=202401010000 and tenji_course is not null and course is not null").fetchone())
print('archive tenji_course==lane',C.execute("select avg(tenji_course=lane) from boats where race_key>=202401010000 and tenji_course is not null").fetchone())
print('archive course==lane',C.execute("select avg(course=lane) from boats where race_key>=202401010000 and course is not null").fetchone())
S=sqlite3.connect('file:/mnt/c/Users/saqya/suimen-collector/suimen.db?mode=ro',uri=True)
print('suimen ex_course==entry_course',S.execute("select avg(b.ex_course=r.entry_course),count(*) from before_entry b join result r on r.race_id=b.race_id and r.lane=b.lane where b.ex_course is not null and r.entry_course is not null").fetchone())
print('suimen ex_course==lane',S.execute("select avg(ex_course=lane) from before_entry where ex_course is not null").fetchone())
print('suimen entry==lane',S.execute("select avg(r.entry_course=r.lane) from result r join before_entry b on r.race_id=b.race_id and r.lane=b.lane where r.entry_course is not null").fetchone())
# tenji_st vs st correlation sample
import numpy as np
a=np.array(C.execute("select tenji_st,st from boats where race_key>=202401010000 and tenji_st is not null and st is not null limit 200000").fetchall())
print('corr tenji_st vs st',np.corrcoef(a[:,0],a[:,1])[0,1],'equal',np.mean(np.abs(a[:,0]-a[:,1])<0.001))
