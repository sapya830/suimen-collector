"""Open API（opendata.db）とアーカイブ（~/fb/features_base.db）の突合。年を引数に。展示タイム・展示進入・展示ST・チルト・着順・3連単払戻。"""
import sqlite3, sys, os, numpy as np, pandas as pd
Y = sys.argv[1]
O = sqlite3.connect("file:analysis/opendata/opendata.db?mode=ro", uri=True)
A = sqlite3.connect("file:" + os.path.expanduser("~/fb/features_base.db") + "?mode=ro", uri=True)
o = pd.read_sql(f"""SELECT CAST(replace(r.race_date,'-','') AS INTEGER)*10000 + r.jcd*100 + r.race_no race_key, b.lane, b.exhibition, b.ex_course, b.ex_st, b.tilt, s.place_number
  FROM race r JOIN before_entry b ON b.race_id=r.id LEFT JOIN result s ON s.race_id=r.id AND s.lane=b.lane WHERE r.race_date LIKE '{Y}%'""", O)
a = pd.read_sql(f"SELECT race_key, lane, tenji_time, tenji_course, tenji_st, tilt, rank FROM boats WHERE race_key BETWEEN {Y}01010000 AND {Y}12319999", A)
print("rows openapi", len(o), "archive", len(a), "archive races", a.race_key.nunique())
m = o.merge(a, on=["race_key", "lane"], how="inner"); print("matched boats", len(m), "races", m.race_key.nunique())
def rate(x, y, tol=1e-6):
    ok = x.notna() & y.notna(); return round(float((np.abs(x[ok] - y[ok]) <= tol).mean()), 4), int(ok.sum())
print("exhibition", rate(m.exhibition, m.tenji_time, 0.005))
print("ex_course", rate(m.ex_course.astype(float), m.tenji_course.astype(float)))
st = pd.to_numeric(m.ex_st.astype(str).str.replace("F", "", regex=False).str.replace("L", "", regex=False), errors="coerce")
print("ex_st(abs)", rate(st.abs(), m.tenji_st.abs(), 0.005))
print("tilt", rate(m.tilt, m.tilt, 0) if False else rate(m["tilt_x"], m["tilt_y"], 0.01))
print("rank", rate(m.place_number.astype(float), pd.to_numeric(m["rank"], errors="coerce")))
