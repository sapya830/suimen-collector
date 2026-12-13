"""単レースのAI予測: 1着確率(AI評価)・AI3連対率・AI展開予想(決まり手)。

- 1着確率  … 学習済みLightGBM＋キャリブレータでレース内正規化した各艇の1着確率。
- AI3連対率 … その1着確率からPlackett-Luceで周辺化（top1/top2/top3）。
- AI展開予想 … モデル1着確率 × 会場別の決まり手条件付き率(cond)で「今レース」、
              会場の実測率(venue_avg)で「場平均」。kimarite未取込なら None。

依存: ml/models/ に model_<stage>.txt / calibrator_<stage>.pkl / features_<stage>.json。
      展開予想は result.kimarite が埋まっていること（run_backfill.py --kinds K --force）。
"""
from __future__ import annotations

import json
import pickle
import sqlite3
from pathlib import Path

import numpy as np

from ml.features import build_features, feature_columns
from ml.trifecta import place_probs
from ml.kimarite import venue_kimarite_rates, kimarite_populated, KIMARITE_ORDER


def load_model(stage: str, models_dir: str = "ml/models"):
    import lightgbm as lgb
    d = Path(models_dir)
    model = lgb.Booster(model_file=str(d / f"model_{stage}.txt"))
    iso = pickle.loads((d / f"calibrator_{stage}.pkl").read_bytes())
    feats = json.loads((d / f"features_{stage}.json").read_text(encoding="utf-8"))["features"]
    return model, iso, feats


def predict_win_probs(conn, race_id: int, stage: str = "pre",
                      models_dir: str = "ml/models"):
    """各艇の1着確率(レース内正規化)を lane 昇順で返す DataFrame(lane,reg_no,name,p)。"""
    df = build_features(conn, stage=stage, require_result=False, race_ids=[race_id])
    if df.empty or len(df) != 6:
        return None
    df = df.sort_values("lane").reset_index(drop=True)
    model, iso, feats = load_model(stage, models_dir)
    missing = [f for f in feats if f not in df.columns]
    for f in missing:                    # 学習時の列が無ければ NaN 埋め（LightGBMはOK）
        df[f] = np.nan
    p = iso.predict(model.predict(df[feats]))
    p = np.clip(p, 1e-6, None)
    df["p"] = p / p.sum()
    out = df[["lane", "reg_no", "name", "p"]].copy()
    # 2026-12-13: 欠けた列を呼び出し側が分かるように残す（予測そのものは従来どおり）
    out.attrs["missing_features"] = missing
    return out


def predict_race(conn, race_id: int, stage: str = "pre",
                 models_dir: str = "ml/models") -> dict:
    """AI評価＋AI3連対率＋AI展開予想をまとめて返す。"""
    if not Path(models_dir, f"model_{stage}.txt").exists():
        return {"error": f"モデル未学習: ml/models/model_{stage}.txt がありません。"
                         f"先に build_features.py と ml.train を実行してください。"}
    wp = predict_win_probs(conn, race_id, stage, models_dir)
    if wp is None:
        return {"error": "特徴量が作れません（6艇そろっていない/番組表未取込）。"}

    jcd = conn.execute("SELECT jcd FROM race WHERE id=?", (race_id,)).fetchone()[0]
    p_by_lane = wp.sort_values("lane")["p"].to_numpy()      # lane1..6
    place = place_probs(p_by_lane)

    kim_ok = kimarite_populated(conn)
    vk = venue_kimarite_rates(conn, jcd) if kim_ok else {"n_races": 0, "venue_avg": {}, "cond": {}}

    boats = []
    for i, row in wp.sort_values("lane").reset_index(drop=True).iterrows():
        lane = int(row["lane"])
        course = lane                       # 事前は枠なりコースで近似
        entry = {
            "lane": lane, "reg_no": int(row["reg_no"]) if row["reg_no"] else None,
            "name": row["name"],
            "win_prob": round(float(place["top1"][i]), 4),
            "top2_prob": round(float(place["top2"][i]), 4),
            "top3_prob": round(float(place["top3"][i]), 4),
        }
        if vk["n_races"]:
            cond_c = vk["cond"].get(course, {})
            avg_c = vk["venue_avg"].get(course, {})
            devs = {}
            for K in KIMARITE_ORDER:
                if K in avg_c or K in cond_c:
                    devs[K] = {
                        "now": round(float(row["p"]) * cond_c.get(K, 0.0), 4),  # 今レース
                        "venue_avg": round(avg_c.get(K, 0.0), 4),               # 場平均
                    }
            entry["kimarite"] = devs
        boats.append(entry)

    missing = list(wp.attrs.get("missing_features", []))
    return {
        "race_id": race_id, "jcd": jcd, "stage": stage,
        # 2026-12-13: 学習時の特徴量列が欠けて NaN で埋めた場合は degraded=True（画面に「精度低下」を出す）
        "degraded": bool(missing), "missing_features": missing,
        "kimarite_available": bool(vk["n_races"]),
        "venue_kimarite_races": vk["n_races"],
        "boats": boats,
    }
