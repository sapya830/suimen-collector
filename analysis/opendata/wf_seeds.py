"""頑健性チェック：乱数シード（bagging/feature_fraction）だけを変えて同じウォークフォワードを5回。
＋ V0 は既存の adj_C_+before.npy（12/8 の Step2 出力）を使った再現も行う。"""
import os, json, gc
from pathlib import Path
src = Path("analysis/opendata/wf_opendata.py").read_text(encoding="utf-8").split("report = {}")[0]
exec(src)
out = {}
def main_rule(r): return [x for x in r["rules"] if x["cap"] == 30 and x["ev_t"] == 1.0][0]
# 再現：既存の補正確率ファイル
Aold = np.full((N, 6), np.nan); Aold[:len(z["rid"])] = np.load(W / "adj_C_+before.npy")
ri, ci, y, padj, _ = run_combo(Aold, False); r = evaluate(ri, ci, y, padj, ~extra)
out["V0_既存adjファイルで再現"] = {k: r[k] for k in ["logloss_market", "logloss_model"]} | {"main": main_rule(r)}
print("repro", out["V0_既存adjファイルで再現"], flush=True)
VARS = {"V0_現行": (~extra, BASE_B, False), "V1_結果補完": (np.ones(N, bool), BASE_B, False), "V2_補完+新特徴量": (np.ones(N, bool), BASE_B + NEW_B, True)}
for seed in [1, 2, 3, 4, 5]:
    AP["seed"] = seed; CP["seed"] = seed
    for tag, (use, fs, newf) in VARS.items():
        A, _ = run_adj(fs, use); ri, ci, y, padj, _ = run_combo(A, newf)
        r = evaluate(ri, ci, y, padj, use); res = {"logloss_market": r["logloss_market"], "logloss_model": r["logloss_model"],
              "rules": [{k: x[k] for k in ["cap", "ev_t", "bets", "roi", "hit_rate_bet", "mdd_yen"]} for x in r["rules"]]}
        if tag != "V0_現行":
            rb = evaluate(ri, ci, y, padj, ~extra); res["base_only_main"] = main_rule(rb)
        out.setdefault(tag, {})[seed] = res
        print(seed, tag, r["logloss_model"], {k: main_rule(r)[k] for k in ["bets", "roi", "mdd_yen"]}, flush=True)
        del A, ri, ci, y, padj; gc.collect()
        Path("analysis/opendata/wf_seeds.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print("DONE", flush=True)
