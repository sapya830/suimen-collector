"""[指摘5] paper 記録の判断時刻監査（suimen.db 読み取りのみ）。
decided_at（UTC）が締切（番組表 close_at, JST）より前か、board_at が締切60秒前以前かを集計する。"""
import os, sqlite3, json
import pandas as pd, numpy as np
ROOT = os.environ.get('SUIMEN_ROOT', '/mnt/c/Users/saqya/suimen-collector')
c = sqlite3.connect(f'file:{ROOT}/suimen.db?mode=ro', uri=True, timeout=60); c.execute('pragma busy_timeout=60000')
out = {}
for t in ('paper_decisions', 'paper_f_decisions', 'paper_win_decisions'):
    cols = [r[1] for r in c.execute(f"pragma table_info({t})")]
    bcol = 'board_at' if 'board_at' in cols else None
    df = pd.read_sql_query(f"select d.race_id, d.decided_at, {('d.'+bcol) if bcol else 'NULL'} board_at, d.status, r.race_date, r.close_at "
                           f"from {t} d join race r on r.id=d.race_id", c)
    close = pd.to_datetime(df.race_date + ' ' + df.close_at) - pd.Timedelta(hours=9)
    dec = pd.to_datetime(df.decided_at.str[:19]); brd = pd.to_datetime(df.board_at.str[:19], errors='coerce')
    s_dec = (close - dec).dt.total_seconds(); s_brd = (close - brd).dt.total_seconds()
    ok = df.status == 'ok'
    q = lambda x: {p: round(float(np.nanpercentile(x, p)), 1) for p in (0, 1, 5, 50, 95, 99, 100)} if x.notna().any() else None
    out[t] = dict(n=len(df), status=df.status.value_counts().to_dict(), period=[df.race_date.min(), df.race_date.max()],
        decided_after_close=int((s_dec < 0).sum()), decided_after_close_ok=int(((s_dec < 0) & ok).sum()),
        decided_earlier_than_58s=int((s_dec > 58.5).sum()),
        sec_before_close_decided=q(s_dec), board_after_T60=int((s_brd < 60).sum()), sec_before_close_board=q(s_brd[ok]),
        skip_notes=df[df.status != 'ok'].merge(pd.read_sql_query(f"select race_id, note from {t}", c), on='race_id').note.str[:20].value_counts().head(8).to_dict())
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
json.dump(out, open(f'{ROOT}/analysis/wf/paper_timing_audit.json', 'w'), ensure_ascii=False, indent=1, default=str)
