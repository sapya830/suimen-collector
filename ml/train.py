"""1着確率モデル（LightGBM二値）の学習・キャリブレーション・評価。

パイプライン
============
1. build_features.py が出した features_<stage>.parquet を読む。
2. **時系列分割**：race_date 昇順にレース単位で train/valid/test に分ける
   （同一レースの6行は必ず同じfoldへ＝リーク防止。ランダムK-foldは使わない）。
3. LightGBM 二値分類（objective=binary, metric=binary_logloss）を early stopping で学習。
4. valid で **Isotonic 回帰キャリブレーション**（予測確率と実測1着率のズレをなめらかに補正）。
5. 予測は各レース6艇で **正規化**（p_i / Σp）して「1着確率」として合計1に整える。
6. test で評価：logloss / AUC / Brier / 本命1着率(top1) / キャリブレーション表 / 会場別。

成果物（--out, 既定 ml/models）:
  model_<stage>.txt        … LightGBM モデル
  calibrator_<stage>.pkl   … Isotonic キャリブレータ
  features_<stage>.json    … 特徴量列・パラメータ
  metrics_<stage>.json     … 評価指標

使い方:
  python -m ml.train --stage pre
  python -m ml.train --stage post --features ml/features_post.parquet
"""
from __future__ import annotations

import argparse
import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

from ml.features import feature_columns


# --- 時系列分割 ------------------------------------------------------------
def time_split(df: pd.DataFrame, valid_frac: float, test_frac: float):
    """race_date 昇順にレース単位で train/valid/test の index を返す。"""
    order = (df[["race_id", "race_date"]].drop_duplicates()
             .sort_values(["race_date", "race_id"]))
    ids = order["race_id"].to_numpy()
    n = len(ids)
    n_test = int(n * test_frac)
    n_valid = int(n * valid_frac)
    n_train = n - n_valid - n_test
    train_ids = set(ids[:n_train])
    valid_ids = set(ids[n_train:n_train + n_valid])
    test_ids = set(ids[n_train + n_valid:])
    m = df["race_id"]
    return (df[m.isin(train_ids)].index,
            df[m.isin(valid_ids)].index,
            df[m.isin(test_ids)].index)


# --- レース内正規化 --------------------------------------------------------
def normalize_within_race(df: pd.DataFrame, p: np.ndarray) -> np.ndarray:
    """6艇の確率を合計1に正規化（1着確率として解釈可能にする）。"""
    s = pd.Series(p, index=df.index)
    total = s.groupby(df["race_id"]).transform("sum").replace(0, np.nan)
    return (s / total).fillna(1.0 / 6).to_numpy()


# --- 評価 ------------------------------------------------------------------
def _top1_hit(df: pd.DataFrame, p: np.ndarray) -> float:
    """本命(=確率最大の艇)が実際に1着だった割合。"""
    tmp = df[["race_id", "is_win"]].copy()
    tmp["p"] = p
    idx = tmp.groupby("race_id")["p"].idxmax()
    return float(tmp.loc[idx, "is_win"].mean())


def _calibration_table(y: np.ndarray, p: np.ndarray, bins: int = 10) -> list[dict]:
    q = pd.qcut(pd.Series(p), bins, duplicates="drop")
    g = pd.DataFrame({"y": y, "p": p, "bin": q}).groupby("bin", observed=True)
    return [{"pred_mean": round(float(r.p.mean()), 4),
             "actual_rate": round(float(r.y.mean()), 4),
             "n": int(len(r))} for _, r in g]


def evaluate(df: pd.DataFrame, y: np.ndarray, p_raw: np.ndarray,
             p_cal: np.ndarray) -> dict:
    from sklearn.metrics import roc_auc_score, log_loss, brier_score_loss
    p_norm = normalize_within_race(df, p_cal)
    out = {
        "n_rows": int(len(df)),
        "n_races": int(df["race_id"].nunique()),
        "base_rate": round(float(y.mean()), 4),
        "auc": round(float(roc_auc_score(y, p_raw)), 4),
        "logloss_raw": round(float(log_loss(y, np.clip(p_raw, 1e-6, 1 - 1e-6))), 4),
        "logloss_cal": round(float(log_loss(y, np.clip(p_cal, 1e-6, 1 - 1e-6))), 4),
        "brier_raw": round(float(brier_score_loss(y, p_raw)), 4),
        "brier_cal": round(float(brier_score_loss(y, p_cal)), 4),
        "top1_hit": round(_top1_hit(df, p_norm), 4),
        "top1_hit_by_lane1": round(float(df.groupby("race_id")["is_win"]
                                         .apply(lambda s: s.iloc[0]).mean()), 4),
        "calibration": _calibration_table(y, p_cal),
    }
    # 会場別 本命1着率
    ven = []
    for jcd, sub in df.assign(p=p_norm).groupby("jcd"):
        ven.append({"jcd": int(jcd), "n_races": int(sub["race_id"].nunique()),
                    "top1_hit": round(_top1_hit(sub, sub["p"].to_numpy()), 4)})
    out["by_venue"] = sorted(ven, key=lambda x: x["jcd"])
    return out


# --- メイン ----------------------------------------------------------------
def main() -> None:
    p = argparse.ArgumentParser(description="1着確率モデル学習")
    p.add_argument("--stage", choices=["pre", "post"], default="pre")
    p.add_argument("--features", default=None, help="parquet/csv パス")
    p.add_argument("--out", default="ml/models")
    p.add_argument("--valid-frac", type=float, default=0.15)
    p.add_argument("--test-frac", type=float, default=0.15)
    p.add_argument("--num-leaves", type=int, default=63)
    p.add_argument("--lr", type=float, default=0.03)
    p.add_argument("--rounds", type=int, default=3000)
    p.add_argument("--early-stop", type=int, default=100)
    args = p.parse_args()

    import lightgbm as lgb
    from sklearn.isotonic import IsotonicRegression

    feat_path = args.features or f"ml/features_{args.stage}.parquet"
    fp = Path(feat_path)
    df = (pd.read_parquet(fp) if fp.suffix == ".parquet"
          else pd.read_csv(fp)).reset_index(drop=True)
    feats = feature_columns(df)
    y = df["is_win"].to_numpy()

    tr, va, te = time_split(df, args.valid_frac, args.test_frac)
    print(f"[{args.stage}] train={len(tr)} valid={len(va)} test={len(te)} "
          f"features={len(feats)}")

    dtr = lgb.Dataset(df.loc[tr, feats], label=y[tr])
    dva = lgb.Dataset(df.loc[va, feats], label=y[va], reference=dtr)
    params = dict(objective="binary", metric="binary_logloss",
                  num_leaves=args.num_leaves, learning_rate=args.lr,
                  feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1,
                  min_data_in_leaf=100, verbose=-1)
    model = lgb.train(params, dtr, num_boost_round=args.rounds,
                      valid_sets=[dtr, dva], valid_names=["train", "valid"],
                      callbacks=[lgb.early_stopping(args.early_stop),
                                 lgb.log_evaluation(200)])

    # キャリブレーション（valid で学習）
    p_va = model.predict(df.loc[va, feats], num_iteration=model.best_iteration)
    iso = IsotonicRegression(out_of_bounds="clip")
    iso.fit(p_va, y[va])

    # test 評価
    dfte = df.loc[te].reset_index(drop=True)
    p_te_raw = model.predict(dfte[feats], num_iteration=model.best_iteration)
    p_te_cal = iso.predict(p_te_raw)
    metrics = evaluate(dfte, dfte["is_win"].to_numpy(), p_te_raw, p_te_cal)
    print("\n=== TEST ===")
    for k in ("n_races", "base_rate", "auc", "logloss_raw", "logloss_cal",
              "brier_raw", "brier_cal", "top1_hit", "top1_hit_by_lane1"):
        print(f"  {k}: {metrics[k]}")
    print("  calibration(pred→actual):",
          [(r["pred_mean"], r["actual_rate"]) for r in metrics["calibration"]])

    # 保存
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    model.save_model(str(outdir / f"model_{args.stage}.txt"),
                     num_iteration=model.best_iteration)
    (outdir / f"calibrator_{args.stage}.pkl").write_bytes(pickle.dumps(iso))
    (outdir / f"features_{args.stage}.json").write_text(
        json.dumps({"features": feats, "params": params,
                    "best_iteration": model.best_iteration}, ensure_ascii=False,
                   indent=2), encoding="utf-8")
    (outdir / f"metrics_{args.stage}.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    imp = sorted(zip(feats, model.feature_importance(importance_type="gain")),
                 key=lambda x: -x[1])[:20]
    print("\n=== 特徴量重要度 top20 (gain) ===")
    for name, g in imp:
        print(f"  {name:28s} {g:12.0f}")
    print(f"\n保存先: {outdir}/")


if __name__ == "__main__":
    main()
