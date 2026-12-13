"""的中率表示の較正チェック（2026-12-11、表示専用・読み取りのみ）。
現行の表示モデル ml/models (pre/post, 学習〜2026-08, 較正2026-09) を
2026-10-01〜12-09 の検証期間（学習に未使用）に当て、3連単の「推定的中率」が実際と合うかを見る。
比較: 60秒前オッズ逆算確率(市場)。WF較正: 10月で isotonic → 11-12月で検証。
出力: analysis/hitrate/result.json, calib.csv
"""
import json, sqlite3, sys, time
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from ml.predict import load_model
from ml.trifecta import trifecta_matrix, COMBOS
from sklearn.isotonic import IsotonicRegression
OUT = ROOT / "analysis/hitrate"; T0 = time.time()
def log(*a): print(f"[{time.time()-T0:5.0f}s]", *a, flush=True)
cidx = {c: i for i, c in enumerate(COMBOS)}
conn = sqlite3.connect(f"file:{ROOT}/suimen.db?mode=ro", uri=True, timeout=60)
pay = pd.read_sql_query("select race_id, combo, amount from payout where bet_type='3t' and race_id in (select id from race where race_date>='2026-10-01')", conn).dropna()
win = {}
amt = {}
for r in pay.itertuples():
    if r.combo in cidx: win.setdefault(r.race_id, set()).add(cidx[r.combo]); amt.setdefault(r.race_id, {})[cidx[r.combo]] = r.amount
bz = np.load(ROOT / "analysis/wf/boards.npz", allow_pickle=True)
_O, _R = bz["O60"], bz["rid"]
keep_o = np.array([d >= "2026-10-01" for d in bz["dates"]])
o60 = {int(r): o for r, o in zip(_R[keep_o], _O[keep_o])}
del _O

def preds(stage):
    fs = [ROOT / f"analysis/wf/{stage}_retrain/feat_{m}.parquet" for m in ("2026-10", "2026-11", "2026-12")]
    df = pd.concat([pd.read_parquet(f) for f in fs if f.exists()], ignore_index=True)
    model, iso, feats = load_model(stage, str(ROOT / "ml/models"))
    for f in feats:
        if f not in df.columns: df[f] = np.nan
    X = df[feats].apply(pd.to_numeric, errors="coerce")
    df["p"] = np.clip(iso.predict(model.predict(X)), 1e-6, None)
    df = df[df.groupby("race_id").lane.transform("count") == 6]
    df["p"] = df.p / df.groupby("race_id").p.transform("sum")
    pv = df.pivot(index="race_id", columns="lane", values="p")
    dates = df.drop_duplicates("race_id").set_index("race_id").race_date.reindex(pv.index)
    keep = [r for r in pv.index if r in win]
    return np.array(keep), dates.reindex(keep).astype(str).to_numpy(), trifecta_matrix(pv.loc[keep].to_numpy())

def hitmat(rids):
    H = np.zeros((len(rids), 120), bool); A = np.zeros((len(rids), 120))
    for i, r in enumerate(rids):
        for k in win[r]: H[i, k] = True; A[i, k] = amt[r][k]
    return H, A

