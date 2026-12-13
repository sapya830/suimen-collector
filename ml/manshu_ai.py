"""AI万舟率（表示専用。購入ルール・本番モデル ml/models/ とは無関係）。
モデル: ml/models_manshu/manshu_{pre,post}.txt（analysis/manshu_ai/manshu_portable.py でアーカイブ2017-2025から学習）
展示が6艇そろっていれば post（展示込み）、なければ pre（出走表のみ）。
"""
from __future__ import annotations
import json, time
from pathlib import Path
import numpy as np
from ml.manshu_feats import race_features, LANE_PRE, LANE_POST

MD = Path(__file__).resolve().parent / "models_manshu"
_M: dict = {}
_CACHE: dict[int, tuple[float, dict | None]] = {}
G = {"A1": 4, "A2": 3, "B1": 2, "B2": 1}


def _model(stage):
    if stage not in _M:
        import lightgbm as lgb
        meta = json.loads((MD / f"manshu_{stage}.json").read_text(encoding="utf-8"))
        _M[stage] = (lgb.Booster(model_file=str(MD / f"manshu_{stage}.txt")), meta)
    return _M[stage]


def _mei(s):
    s = s or ""
    if "優勝" in s and "準" not in s: return 3
    if "準優" in s: return 2
    if any(k in s for k in ("選抜", "特選", "ドリーム")): return 1
    if "予選" in s: return 0
    return -1


def _st(x):
    if x is None or x == "": return np.nan
    s = str(x).strip()
    try:
        if s.startswith("F"): return -float(s[1:])
        if s.startswith("L"): return np.nan
        return float(s)
    except ValueError:
        return np.nan


def predict(conn, race_ids, ttl=60):
    """{race_id: {"p":確率, "stage":"pre"/"post", "base":学習期間の平均}}。作れないレースは None。"""
    now = time.time(); out = {}; need = []
    for r in race_ids:
        c = _CACHE.get(r)
        if c and now - c[0] < ttl: out[r] = c[1]
        else: need.append(r)
    if not need: return out
    q = ",".join("?" * len(need))
    races = {r[0]: r for r in conn.execute(f"""SELECT r.id, r.jcd, r.race_no, r.distance_m, r.grade_class, bi.wind_speed_m, bi.wave_cm
        FROM race r LEFT JOIN before_info bi ON bi.race_id=r.id WHERE r.id IN ({q})""", need)}
    ent: dict[int, dict] = {}
    for row in conn.execute(f"""SELECT pe.race_id, pe.lane, pe.grade, pe.nat_win, pe.nat_top2, pe.loc_win, pe.loc_top2, pe.motor_top2,
             pe.boat_top2, pe.age, pe.weight, rc.sex, be.exhibition, be.ex_st, be.ex_course, be.weight_kg
        FROM program_entry pe LEFT JOIN racer rc ON rc.reg_no=pe.reg_no
        LEFT JOIN before_entry be ON be.race_id=pe.race_id AND be.lane=pe.lane WHERE pe.race_id IN ({q})""", need):
        ent.setdefault(row[0], {})[row[1]] = row
    for st in ("pre", "post"):
        ids = []
        for r in need:
            e = ent.get(r, {})
            if r not in races or len(e) != 6: continue
            has_ex = all(e[l][12] for l in range(1, 7))
            if (st == "post") == has_ex: ids.append(r)
        if not ids: continue
        n = len(ids)
        lane = {f: np.full((n, 6), np.nan) for f in (LANE_POST if st == "post" else LANE_PRE)}
        race = {f: np.full(n, np.nan) for f in ["jcd", "race_no", "kyori", "mei", "pre_wind", "pre_wave", "women"]}
        for i, r in enumerate(ids):
            _, jcd, rno, dist, gc, wind, wave = races[r]
            e = ent[r]
            race["jcd"][i] = jcd; race["race_no"][i] = rno; race["kyori"][i] = dist or 1800; race["mei"][i] = _mei(gc)
            if st == "post":
                race["pre_wind"][i] = np.nan if wind is None else wind; race["pre_wave"][i] = np.nan if wave is None else wave
            race["women"][i] = sum(1 for l in range(1, 7) if e[l][11] == 2)
            for l in range(1, 7):
                x = e[l]; j = l - 1
                vals = {"g": G.get(x[2]), "nat_win": x[3], "nat2": x[4], "loc_win": x[5], "loc2": x[6], "motor2": x[7],
                        "boat2": x[8], "age": x[9], "weight": x[15] if x[15] else x[10], "tenji_time": x[12], "tenji_st": _st(x[13]),
                        "course": x[14] if x[14] else l}
                for f in lane:
                    v = vals.get(f)
                    lane[f][i, j] = np.nan if v is None else v
        XX, F = race_features(race, lane, st)
        model, meta = _model(st)
        assert F == meta["features"], "特徴量の並びが学習時と違う"
        p = model.predict(XX)
        for r, v in zip(ids, p):
            out[r] = {"p": round(float(v), 4), "stage": st, "base": round(meta["base_rate"], 4)}
    for r in need:
        out.setdefault(r, None); _CACHE[r] = (now, out[r])
    return out
