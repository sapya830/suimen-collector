"""項目1 追加: シード5通りの予測を平均（アンサンブル）して評価。シードによるぶれを除いた値を見る。
しきい値の選択バイアス確認のため、月別（10・11月＝選択用、12月＝確認用）も出す。"""
import json, gc, sys
from pathlib import Path
sys.argv = ["x"]
src = Path("analysis/wf_odds.py").read_text(encoding="utf-8").split("use = np.ones(N, bool)")[0]
sys.path.insert(0, str(Path("analysis").resolve().parents[0]))
__file__ = str(Path("analysis/wf_odds.py").resolve())
exec(src)
use = np.ones(N, bool); out = {}
OUTF = Path("analysis/wf/wf_odds_ens.json")
for tag in sys.argv[1:] if len(sys.argv) > 1 else ["V4_市場+オッズ時系列のみ", "V3_基準+オッズ時系列", "V1_基準"]:
    fs, newf = VARS[tag]; PS = []
    for seed in [1, 2, 3, 4, 5]:
        AP["seed"] = seed; CP["seed"] = seed
        A, _ = run_adj(fs, use); ri, ci, y, padj, _ = run_combo(A, newf); PS.append(padj); del A; gc.collect()
    padj = np.nanmean(np.stack(PS), 0)
    r = evaluate(ri, ci, y, padj, use)
    mon = mon_r[ri]; od = O60[ri, ci]; ev = padj * od; R = np.where(y == 1, amt[ri], 0.)
    grid = []
    for cap in [20, 30, 50, 100]:
        for t_ in [1.0, 1.02, 1.05, 1.08, 1.1, 1.15]:
            row = {"cap": cap, "ev_t": t_}
            for nm, mm in [("oct_nov", (mon == "2026-10") | (mon == "2026-11")), ("dec", mon == "2026-12"), ("all", ~np.isnan(padj))]:
                s = ~np.isnan(padj) & mm & (ev > t_) & (od < cap)
                row[nm] = [int(s.sum()), round(float(R[s].sum() / max(1, s.sum() * 100)), 4)]
            grid.append(row)
    out[tag] = {"logloss_market": r["logloss_market"], "logloss_model": r["logloss_model"], "bins": r["bins"], "rules": r["rules"], "grid": grid}
    print(tag, r["logloss_model"], [(g["cap"], g["ev_t"], g["oct_nov"], g["dec"], g["all"]) for g in grid], flush=True)
    OUTF.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    del PS, ri, ci, y, padj; gc.collect()
print("DONE", flush=True)
