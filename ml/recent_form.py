"""直近調子（時系列）特徴量を自前の結果履歴から生成する。

リーク防止の原則（最重要）
==========================
各(レース×艇)の直近調子は、**そのレース日より前に確定した結果だけ**から計算する。
実装は「選手ごと(またはモーター/ボートごと)に時系列ソート → rolling集計 → shift(1)」で、
現在レース自身の結果を必ず除外する。min_periods=1 で履歴が浅い行は部分集計、
履歴ゼロは NaN（LightGBM はそのまま扱える）。

生成する主な特徴量（すべて過去のみ・接頭辞 rf_ / mot_ / boat_）
  選手:  直近4/10走の1着率・2連対率・3連対率, 直近10走平均着順・平均ST,
         通算(その時点まで)勝率・2連率, 出走履歴数, 前走からの日数,
         当地(同jcd)直近10走2連率
  機材:  当地モーター直近2連率, 当地ボート直近2連率

使い方:
  from ml.recent_form import build_recent_form
  rf = build_recent_form(conn)          # index=(race_id, lane) の DataFrame
  df = df.merge(rf, on=["race_id","lane"], how="left")
"""
from __future__ import annotations

import sqlite3

import numpy as np
import pandas as pd

from ml.features import parse_st

# 履歴テーブルを引く（result=確定着順に race のメタを付与）
_HIST_SQL = """
SELECT r.id AS race_id, r.race_date, r.jcd,
       res.lane, res.reg_no, res.motor_no, res.boat_no,
       res.entry_course, res.rank, res.start_timing
FROM race r
JOIN result res ON res.race_id = r.id
"""


def _roll_shift(df: pd.DataFrame, by, col: str, window: int, stat: str = "mean") -> pd.Series:
    """by ごとに col を時系列 rolling 集計し shift(1) で自レースを除外して返す。

    df は事前に (race_date, race_id) で昇順ソートされている前提。
    """
    def f(s: pd.Series) -> pd.Series:
        return getattr(s.rolling(window, min_periods=1), stat)().shift(1)
    return df.groupby(by, sort=False)[col].transform(f)


def _expand_shift(df: pd.DataFrame, by, col: str, stat: str = "mean") -> pd.Series:
    def f(s: pd.Series) -> pd.Series:
        return getattr(s.expanding(min_periods=1), stat)().shift(1)
    return df.groupby(by, sort=False)[col].transform(f)


def build_recent_form(conn: sqlite3.Connection) -> pd.DataFrame:
    """(race_id, lane) をキーに直近調子特徴量を返す（過去のみ・リーク無し）。"""
    h = pd.read_sql_query(_HIST_SQL, conn)
    if h.empty:
        return pd.DataFrame(columns=["race_id", "lane"])

    # 着順・成果
    rank_num = pd.to_numeric(h["rank"], errors="coerce")   # F/L/失格→NaN
    h["rank_num"] = rank_num
    h["is_win"] = (rank_num == 1).astype("float")
    h["is_top2"] = (rank_num <= 2).astype("float")
    h["is_top3"] = (rank_num <= 3).astype("float")
    # 完走しなかった行(F/L等)は is_* を NaN 扱いにして平均から除外
    dnf = rank_num.isna()
    for c in ("is_win", "is_top2", "is_top3"):
        h.loc[dnf, c] = np.nan
    h["st_val"] = h["start_timing"].map(lambda s: parse_st(s)[0])
    h["date"] = pd.to_datetime(h["race_date"])

    h = h.sort_values(["race_date", "race_id", "lane"]).reset_index(drop=True)

    out = h[["race_id", "lane"]].copy()

    # --- 選手 直近成績 ---
    out["rf_win_l4"] = _roll_shift(h, "reg_no", "is_win", 4)
    out["rf_win_l10"] = _roll_shift(h, "reg_no", "is_win", 10)
    out["rf_top2_l10"] = _roll_shift(h, "reg_no", "is_top2", 10)
    out["rf_top3_l10"] = _roll_shift(h, "reg_no", "is_top3", 10)
    out["rf_avgrank_l10"] = _roll_shift(h, "reg_no", "rank_num", 10)
    out["rf_avgst_l10"] = _roll_shift(h, "reg_no", "st_val", 10)
    out["rf_career_win"] = _expand_shift(h, "reg_no", "is_win")
    out["rf_career_top2"] = _expand_shift(h, "reg_no", "is_top2")

    # 出走履歴数（その時点までの本数）＝経験・信頼度の重み
    out["rf_races_prior"] = h.groupby("reg_no", sort=False).cumcount()

    # 前走からの日数（休養・使い込み）
    prev_date = h.groupby("reg_no", sort=False)["date"].shift(1)
    out["rf_days_since_last"] = (h["date"] - prev_date).dt.days

    # 当地（同jcd）直近10走2連率
    out["rf_venue_top2_l10"] = _roll_shift(h, ["reg_no", "jcd"], "is_top2", 10)
    # 直近10走で入った進入コースの平均（コース慣れ/枠なり傾向）
    out["rf_avg_course_l10"] = _roll_shift(h, "reg_no", "entry_course", 10)

    # --- 機材 当地直近成績 ---
    out["mot_top2_l20"] = _roll_shift(h, ["jcd", "motor_no"], "is_top2", 20)
    out["mot_win_l20"] = _roll_shift(h, ["jcd", "motor_no"], "is_win", 20)
    out["boat_top2_l20"] = _roll_shift(h, ["jcd", "boat_no"], "is_top2", 20)

    return out


if __name__ == "__main__":
    from collector.db import connect
    c = connect()
    rf = build_recent_form(c)
    print("recent_form rows:", len(rf), "cols:", list(rf.columns))
    print(rf.describe().T[["count", "mean", "std", "min", "max"]])
