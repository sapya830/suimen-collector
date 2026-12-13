"""推定的中率（表示専用。購入ルール・本番モデルは変えない）。2026-12-11 追加。

AIの3連単確率（1着確率→Plackett-Luce）は高確率側で過大に出る（検証期間で上位6点 予測46%→実際35%）。
そこで ml/models_hitrate/calib_{pre,post}.json の較正（analysis/hitrate/ で 10月学習→11-12月検証）を通し、
「実際に当たる確率」に直した値を返す。

day_hitrates(conn, race_ids) -> {race_id: {"stage","top":[{"combo","p","raw"}...上位20], "cum":[上位1..20点の累積的中率]}}
calibrate(probs, stage) -> 較正済み確率（配列）
"""
from __future__ import annotations
import json, time
from pathlib import Path
import numpy as np

MD = Path(__file__).resolve().parent / "models_hitrate"
_CAL: dict = {}
_CACHE: dict[int, tuple[float, dict | None]] = {}
_MODEL: dict = {}


def _cal(stage):
    if stage not in _CAL:
        p = MD / f"calib_{stage}.json"
        _CAL[stage] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    return _CAL[stage]


def calibrate(probs, stage: str):
    """AIの3連単確率 → 推定的中率。較正ファイルが無ければそのまま返す。"""
    p = np.asarray(probs, dtype=float)
    c = _cal(stage)
    if not c:
        return p
    if c.get("method") == "logit" and "logit" in c:
        a, b = c["logit"]["a"], c["logit"]["b"]
        q = np.clip(p, 1e-6, 1 - 1e-6)
        return 1 / (1 + np.exp(-(a + b * np.log(q / (1 - q)))))
    bx, by = np.asarray(c["x"]), np.asarray(c["y"])
    out = np.interp(p, bx, by)
    hi = p > bx[-1]; out[hi] = np.minimum(1, p[hi] * by[-1] / bx[-1])   # 範囲外は端ビンの比率で比例
    lo = p < bx[0]; out[lo] = p[lo] * by[0] / max(bx[0], 1e-9)
    return out


_PLACE: dict = {}


def place_calibrate(probs, stage: str, kind: str):
    """AIの2連対(kind='top2')・3連対('top3')確率 → 補正後（表示専用、2026-12-14）。
    ml/models_hitrate/place_{stage}.json（analysis/ui_stage3/place_calib.py、11/1〜25で作り11/26〜12/9で検証）。無ければ None。"""
    if stage not in _PLACE:
        f = MD / f"place_{stage}.json"
        _PLACE[stage] = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    c = _PLACE[stage]
    if not c or kind not in c:
        return None
    return np.interp(np.asarray(probs, dtype=float), c[kind]["x"], c[kind]["y"])


def _model(stage):
    if stage not in _MODEL:
        from ml.predict import load_model
        _MODEL[stage] = load_model(stage, str(Path(__file__).resolve().parent / "models"))
    return _MODEL[stage]


def day_hitrates(conn, race_ids, ttl=60, top=20):
    from ml.features import build_features
    from ml.trifecta import trifecta_matrix, COMBOS
    now = time.time(); out = {}; need = []
    for r in race_ids:
        c = _CACHE.get(r)
        if c and now - c[0] < ttl: out[r] = c[1]
        else: need.append(r)
    if not need:
        return out
    q = ",".join("?" * len(need))
    has_ex = {r for (r,) in conn.execute(
        f"SELECT DISTINCT race_id FROM before_entry WHERE exhibition IS NOT NULL AND race_id IN ({q})", need)}
    for stage in ("pre", "post"):
        ids = [r for r in need if (r in has_ex) == (stage == "post")]
        if not ids:
            continue
        df = build_features(conn, stage=stage, require_result=False, race_ids=ids)
        if df.empty:
            continue
        df = df[df.groupby("race_id").lane.transform("count") == 6].sort_values(["race_id", "lane"])
        if df.empty:
            continue
        model, iso, feats = _model(stage)
        for f in feats:
            if f not in df.columns: df[f] = np.nan
        p = np.clip(iso.predict(model.predict(df[feats])), 1e-6, None)
        df = df.assign(p=p)
        df["p"] = df.p / df.groupby("race_id").p.transform("sum")
        pv = df.pivot(index="race_id", columns="lane", values="p")
        M = trifecta_matrix(pv.to_numpy())
        C = calibrate(M, stage)
        for i, rid in enumerate(pv.index):
            o = np.argsort(-M[i])[:top]
            out[int(rid)] = {"stage": stage,
                             "top": [{"combo": COMBOS[k], "p": round(float(C[i, k]), 4), "raw": round(float(M[i, k]), 4)} for k in o],
                             "cum": [round(float(x), 4) for x in np.cumsum(C[i, o])]}
    for r in need:
        out.setdefault(r, None); _CACHE[r] = (now, out[r])
    return out
