"""suimen.db から LightGBM 学習用の特徴量テーブルを作る。

設計方針
========
- 1行 = 1(レース×艇)。ターゲットは is_win（そのレースで1着なら1）。
- **予測時点でリークを厳密に分離**する。stage 引数で使える列を切り替える:
    stage="pre"  … 締切前に確定する列のみ（番組表B・選手期別成績・会場特性）。
                   before_*（直前情報）と result（着順・進入・ST）は一切使わない。
    stage="post" … pre に加えて直前情報（展示T・チルト・展示進入/ST・水面気象）を使う。
                   展示航走後の予測に対応。
  どちらの stage でも result / payout / odds_ts は特徴量に入れない（= 未来情報）。
  result はターゲット is_win を作るためだけに使い、作成後に破棄する。

- 強い予測子は「レース内相対量」。各指標について、同一レース6艇内での
  順位・偏差(z)・最上位との差・平均との差を派生させる（フィールド強度で正規化）。

使い方（プログラムから）:
    from ml.features import build_features
    df = build_features(conn, stage="pre")     # pandas.DataFrame
    X, y = df[feature_columns(df)], df["is_win"]

コマンド実行は build_features.py を参照。
"""
from __future__ import annotations

import re
import sqlite3
from typing import Literal

import numpy as np
import pandas as pd

Stage = Literal["pre", "post"]

# --- カテゴリ・エンコード表 -------------------------------------------------
GRADE_ORD = {"A1": 4, "A2": 3, "B1": 2, "B2": 1}
WATER_ORD = {"淡水": 0, "汽水": 1, "海水": 2}
TIDE_ORD = {"なし": 0, "小": 1, "大": 2}

# 特徴量に含めない列（ID・メタ・ラベル・リーク源）。jcd/lane は特徴量として残す。
_EXCLUDE = {
    "race_id", "race_date", "race_no", "reg_no", "motor_no", "boat_no",
    "name", "_rank", "is_win", "grade", "water_type", "tide_impact",
    "ex_st",  # 文字列。パース済みの ex_st_val / ex_st_is_f / ex_st_is_l を使う
    "before_weather",
}

# レース内相対量を作る指標（値が大きいほど良い＝昇順で不利）
_REL_HIGHER_BETTER = [
    "nat_win", "loc_win", "nat_top2", "loc_top2", "motor_top2", "boat_top2",
    "racer_win_rate", "racer_top2_rate", "course_top2_rate",
]
# 値が小さいほど良い指標（展示タイム・ST）。相対化の際に符号を反転して扱う
_REL_LOWER_BETTER = ["exhibition", "ex_st_val", "racer_avg_st", "course_avg_st"]


# DB由来の数値列（全NULL時に object 型になるのを防ぐ）
_NUMERIC_DB_COLS = [
    "distance_m", "age", "prog_weight", "nat_win", "nat_top2", "loc_win", "loc_top2",
    "motor_no", "motor_top2", "boat_no", "boat_top2", "hayami",
    "racer_win_rate", "racer_top2_rate", "racer_avg_st",
    "course_top2_rate", "course_avg_st", "course_avg_start_order",
    "exhibition", "tilt", "weight_kg", "ex_course",
    "temp_c", "wind_speed_m", "wind_dir_code", "water_temp_c", "wave_cm",
    "excourse_top2_rate", "excourse_avg_st",
]


# --- SQL -------------------------------------------------------------------
_BASE_SQL = """
SELECT
  r.id AS race_id, r.race_date, r.jcd, r.race_no,
  r.distance_m, r.pit_fixed,
  pe.lane, pe.reg_no, pe.name, pe.age, pe.weight AS prog_weight, pe.grade,
  pe.nat_win, pe.nat_top2, pe.loc_win, pe.loc_top2,
  pe.motor_no, pe.motor_top2, pe.boat_no, pe.boat_top2, pe.hayami,
  rc.win_rate  AS racer_win_rate,
  rc.top2_rate AS racer_top2_rate,
  rc.avg_st    AS racer_avg_st,
  cs.top2_rate       AS course_top2_rate,
  cs.avg_st          AS course_avg_st,
  cs.avg_start_order AS course_avg_start_order,
  vc.water_type, vc.tide_impact, vc.floodgate, vc.river_flow,
  res.rank AS _rank
FROM race r
JOIN program_entry pe            ON pe.race_id = r.id
LEFT JOIN racer rc               ON rc.reg_no  = pe.reg_no
LEFT JOIN racer_course_stats cs  ON cs.reg_no  = pe.reg_no AND cs.course = pe.lane
LEFT JOIN venue_characteristics vc ON vc.jcd   = r.jcd
LEFT JOIN result res             ON res.race_id = r.id AND res.lane = pe.lane
"""

# post 追加列（直前情報）
_POST_COLS = """,
  be.exhibition, be.tilt, be.weight_kg, be.ex_course, be.ex_st,
  bi.temp_c, bi.wind_speed_m, bi.wind_dir_code, bi.water_temp_c,
  bi.wave_cm, bi.weather AS before_weather,
  csx.top2_rate AS excourse_top2_rate,
  csx.avg_st    AS excourse_avg_st
"""
_POST_JOINS = """
LEFT JOIN before_entry be        ON be.race_id = r.id AND be.lane = pe.lane
LEFT JOIN before_info bi         ON bi.race_id = r.id
LEFT JOIN racer_course_stats csx ON csx.reg_no = pe.reg_no AND csx.course = be.ex_course
"""


def _query(stage: Stage) -> str:
    if stage == "pre":
        return _BASE_SQL
    if stage == "post":
        # SELECT 句末（FROM の直前）に post 列を差し込み、JOIN を追加
        head, _, tail = _BASE_SQL.partition("\nFROM race r")
        return head + _POST_COLS + "\nFROM race r" + tail + _POST_JOINS
    raise ValueError(f"stage は 'pre' か 'post': {stage!r}")


# --- 展示ST パース ---------------------------------------------------------
def parse_st(s: str | None) -> tuple[float | None, int, int]:
    """展示ST文字列 → (数値, is_f, is_l)。

    '.12'→0.12, '0.15'→0.15, 'F'/'F.02'→フライング(is_f=1, 値は負), 'L'→出遅れ。
    数値が取れない・欠損は (None,0,0)。
    """
    if s is None:
        return None, 0, 0
    t = str(s).strip()
    if t == "" or t in {"-", "―"}:
        return None, 0, 0
    is_f = 1 if "F" in t.upper() else 0
    is_l = 1 if "L" in t.upper() else 0
    m = re.search(r"\d*\.?\d+", t)
    val = float(m.group()) if m else None
    if val is not None and val < 1:  # '.12' 表記の 0.xx 秒
        val = round(val, 3)
    if is_f and val is not None:
        val = -abs(val)  # フライングは負として区別
    if is_l:
        val = None       # 出遅れは数値なし（フラグで表現）
    return val, is_f, is_l


# --- レース内相対特徴量 ----------------------------------------------------
def _add_relative(df: pd.DataFrame, cols: list[str], higher_better: bool) -> pd.DataFrame:
    g = df.groupby("race_id")
    for c in cols:
        if c not in df.columns:
            continue
        v = df[c]
        gmean = g[c].transform("mean")
        gstd = g[c].transform("std").replace(0, np.nan)
        gmax = g[c].transform("max")
        gmin = g[c].transform("min")
        df[f"{c}_z"] = (v - gmean) / gstd
        df[f"{c}_dmean"] = v - gmean
        if higher_better:
            df[f"{c}_dbest"] = v - gmax
            df[f"{c}_rank"] = g[c].rank(ascending=False, method="min")
        else:
            df[f"{c}_dbest"] = v - gmin
            df[f"{c}_rank"] = g[c].rank(ascending=True, method="min")
    return df


# --- メイン ----------------------------------------------------------------
def _mask_broken_boat(df: pd.DataFrame) -> None:
    """出走表の列ずれで壊れた行を欠損扱いにする（学び直し用。2026-12-14 承認 saku）。
    旧パーサは3桁の番号や10以上の勝率・100.00 が直前の値と空白なしで続くと列がずれた
    （芦屋・福岡は 2025-07 以降ほぼ全行）。目印は boat_no か motor_no が NULL、または boat_top2>100。
      ・boat_top2 は欠損に
      ・motor_no が取れている行（艇番が motor_top2 に連結した形）は motor_top2 を小数2桁に丸める
      ・motor_no が取れていない行（勝率10以上・100.00 などもっと前でずれた形）は nat_top2〜motor_top2 も欠損に
    推論（predict・paper）は既定 False のまま。パーサ修正後の行は目印に当たらない。"""
    need = ("boat_no", "boat_top2", "motor_no", "motor_top2")
    if any(c not in df.columns for c in need):
        return
    bad = df["boat_no"].isna() | df["motor_no"].isna() | (df["boat_top2"] > 100)
    if not bad.any():
        return
    df.loc[bad, "boat_top2"] = np.nan
    glued = bad & df["motor_no"].notna()
    df.loc[glued, "motor_top2"] = df.loc[glued, "motor_top2"].round(2)
    early = bad & df["motor_no"].isna()
    for c in ("nat_top2", "loc_win", "loc_top2", "motor_top2"):
        if c in df.columns:
            df.loc[early, c] = np.nan


def build_features(
    conn: sqlite3.Connection,
    stage: Stage = "pre",
    require_result: bool = True,
    only_full6: bool = True,
    require_before: bool = False,
    race_ids: list[int] | None = None,
    mask_broken_boat: bool = False,
) -> pd.DataFrame:
    """特徴量テーブルを DataFrame で返す。

    require_result=True … 着順が取れる（=学習可能な）行だけ残す。
                          推論用に着順不問で欲しい場合は False。
    only_full6=True     … 出走6艇そろったレースだけ（欠場等を除外）。
    require_before=True … stage="post" で直前情報(展示タイム)が6艇そろうレースだけ残す。
                          直前情報はリアルタイム収集分のみのため、postの実効サンプルに限定する。
    race_ids            … 指定すると該当レースだけ（単レース推論を高速化）。
    """
    sql, params = _query(stage), ()
    if race_ids:
        ph = ",".join("?" * len(race_ids))
        sql = sql + f"\nWHERE r.id IN ({ph})"
        params = tuple(race_ids)
    df = pd.read_sql_query(sql, conn, params=params)
    if df.empty:
        return df
    # 数値列が対象レースで全て NULL だと object 型になり LightGBM が落ちる
    # （例: 早見 hayami 未掲載の番組）。値は変えず数値型(NaN)にそろえる。2026-12-10
    for c in _NUMERIC_DB_COLS:
        if c in df.columns and df[c].dtype == object:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    if mask_broken_boat:
        _mask_broken_boat(df)

    # --- ターゲット --------------------------------------------------------
    rank_num = pd.to_numeric(df["_rank"], errors="coerce")  # '01'..'06'→1..6, F/L→NaN
    df["is_win"] = (rank_num == 1).astype("int8")
    if require_result:
        # そのレースに1着が1艇だけ確定しているものに限る（中止・返還を除外）
        winners = df.groupby("race_id")["is_win"].transform("sum")
        df = df[winners == 1].copy()
    if only_full6:
        cnt = df.groupby("race_id")["lane"].transform("count")
        df = df[cnt == 6].copy()
    if require_before and stage == "post" and "exhibition" in df.columns:
        # 直前情報(展示タイム)が6艇そろうレースだけ（postの実効サンプル）
        ok = df.groupby("race_id")["exhibition"].transform(lambda s: s.notna().sum() == 6)
        df = df[ok].copy()

    # --- カテゴリ・エンコード ----------------------------------------------
    df["grade_ord"] = df["grade"].map(GRADE_ORD)
    df["water_ord"] = df["water_type"].map(WATER_ORD)
    df["tide_ord"] = df["tide_impact"].map(TIDE_ORD)
    for c in ("floodgate", "river_flow", "pit_fixed"):
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype("int8")

    # --- 展示ST（post のみ） ----------------------------------------------
    if stage == "post" and "ex_st" in df.columns:
        parsed = df["ex_st"].map(parse_st)
        df["ex_st_val"] = parsed.map(lambda x: x[0])
        df["ex_st_is_f"] = parsed.map(lambda x: x[1]).astype("int8")
        df["ex_st_is_l"] = parsed.map(lambda x: x[2]).astype("int8")

    # --- レース内相対特徴量 ------------------------------------------------
    df = _add_relative(df, _REL_HIGHER_BETTER, higher_better=True)
    lower = [c for c in _REL_LOWER_BETTER if c in df.columns]
    df = _add_relative(df, lower, higher_better=False)

    df = df.sort_values(["race_date", "race_id", "lane"]).reset_index(drop=True)
    return df


def feature_columns(df: pd.DataFrame) -> list[str]:
    """学習に使う特徴量列名（ID・メタ・ラベル・リーク源を除外、jcd/lane は含む）。"""
    return [c for c in df.columns if c not in _EXCLUDE and df[c].dtype != object]


def assert_no_leakage(df: pd.DataFrame, stage: Stage) -> None:
    """リーク源が特徴量に混入していないか自己検査（テスト/実行時ガード）。"""
    feats = set(feature_columns(df))
    forbidden = {"_rank", "is_win", "race_time"}
    if stage == "pre":
        forbidden |= {
            "exhibition", "tilt", "weight_kg", "ex_course",
            "ex_st_val", "ex_st_is_f", "ex_st_is_l",
            "temp_c", "wind_speed_m", "wind_dir_code", "water_temp_c", "wave_cm",
            "excourse_top2_rate", "excourse_avg_st",
        }
    bad = feats & forbidden
    if bad:
        raise AssertionError(f"[{stage}] リーク列が特徴量に混入: {sorted(bad)}")
