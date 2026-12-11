"""[指摘2b] 選手期別成績（racer / racer_course_stats は最新1期のみ）の漏れの影響を測る。月次WF（wf_baseline と同じ設定）。
 variants: full（現行）/ asof（集計期間が終わり公開されるまでのレースでは racer・course 系を NaN）/ drop（racer・course 系を除外）
読み取りのみ。入力 analysis/wf/features_pre_all.parquet（ROOT側, wf_baseline のキャッシュ）。"""
import os, sys, json, time
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np, pandas as pd, lightgbm as lgb
from sklearn.isotonic import IsotonicRegression
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ml.features import feature_columns
ROOT = os.environ.get('SUIMEN_ROOT', '/mnt/c/Users/saqya/suimen-collector')
PUBLISHED = os.environ.get('RACER_PUBLISHED', '2026-05-15')  # 2026後期(集計2025-11-01〜2026-04-30, fan2604)の公開日の仮定
df = pd.read_parquet(f'{ROOT}/analysis/wf/features_pre_all.parquet')
feats = feature_columns(df)
RC = [c for c in feats if c.startswith(('racer_', 'course_'))]
print('rows', len(df), 'racer/course feats', len(RC), RC[:6], flush=True)
MONTHS = ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"]
params = dict(objective="binary", metric="binary_logloss", num_leaves=63, learning_rate=0.05, feature_fraction=0.8,
              bagging_fraction=0.8, bagging_freq=1, min_data_in_leaf=100, verbose=-1, seed=0)
def run(D, fs):
    res = {}
    for m in MONTHS:
        start = m + "-01"; nxt = (datetime.strptime(start, "%Y-%m-%d") + timedelta(days=32)).strftime("%Y-%m-01")
        hist = D[D.race_date < start]; te = D[(D.race_date >= start) & (D.race_date < nxt)]
        if te.empty: continue
        ids = hist[["race_id", "race_date"]].drop_duplicates().sort_values(["race_date", "race_id"]).race_id.to_numpy()
        va = hist.race_id.isin(set(ids[int(len(ids) * 0.9):])); tr = ~va
        mdl = lgb.train(params, lgb.Dataset(hist.loc[tr, fs], hist.loc[tr, "is_win"]), 3000,
                        valid_sets=[lgb.Dataset(hist.loc[va, fs], hist.loc[va, "is_win"])], callbacks=[lgb.early_stopping(100, verbose=False)])
        iso = IsotonicRegression(out_of_bounds="clip").fit(mdl.predict(hist.loc[va, fs], num_iteration=mdl.best_iteration), hist.loc[va, "is_win"])
        p = iso.predict(mdl.predict(te[fs], num_iteration=mdl.best_iteration))
        t = te[["race_id", "is_win"]].copy(); t["p"] = p; t["p"] = t.p / t.groupby("race_id").p.transform("sum")
        w = t[t.is_win == 1]; res[m] = dict(races=int(len(w)), ll_winner=float(-np.log(np.clip(w.p, 1e-9, 1)).mean()),
                                            top1_hit=float((t.loc[t.groupby('race_id').p.idxmax(), 'is_win']).mean()))
        print(m, res[m], flush=True)
    tot = sum(v['races'] for v in res.values())
    res['all'] = dict(races=tot, ll_winner=sum(v['ll_winner'] * v['races'] for v in res.values()) / tot,
                      top1_hit=sum(v['top1_hit'] * v['races'] for v in res.values()) / tot)
    return res
out = {}
out['full'] = run(df, feats)
d2 = df.copy(); d2.loc[d2.race_date < PUBLISHED, RC] = np.nan
out['asof'] = run(d2, feats); del d2
out['drop'] = run(df, [f for f in feats if f not in RC])
out['meta'] = dict(published_assumed=PUBLISHED, racer_feats=RC)
Path(f'{ROOT}/analysis/wf/baseline_asof.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
print(json.dumps({k: v['all'] for k, v in out.items() if k != 'meta'}, indent=1)); print('DONE')
