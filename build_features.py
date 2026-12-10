#!/usr/bin/env python3
"""suimen.db から特徴量テーブルを生成して保存する（学習の前段）。

stage ごとにリークを分離して出力する:
  pre  … 締切前に確定する列のみ（事前予測 = UIの「AI評価」向け）
  post … pre + 直前情報（展示後予測 = UIの「展開予想」向け）

使い方:
  python build_features.py                     # pre/post 両方を parquet 出力
  python build_features.py --stage pre         # pre だけ
  python build_features.py --format csv        # csv 出力（pyarrow 不要）
  python build_features.py --out ml/out        # 出力先ディレクトリ

出力: <out>/features_<stage>.parquet(.csv) と、特徴量列一覧 features_<stage>.cols.txt
"""
from __future__ import annotations

import argparse
from pathlib import Path

from collector.db import connect
from ml.features import build_features, feature_columns, assert_no_leakage


def _save(df, cols, path_noext: Path, fmt: str) -> str:
    path_noext.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "parquet":
        try:
            out = path_noext.with_suffix(".parquet")
            df.to_parquet(out, index=False)
        except Exception as e:  # pyarrow 無い等 → csv フォールバック
            print(f"  parquet 失敗({e}) → csv にフォールバック")
            out = path_noext.with_suffix(".csv")
            df.to_csv(out, index=False)
    else:
        out = path_noext.with_suffix(".csv")
        df.to_csv(out, index=False)
    path_noext.with_suffix(".cols.txt").write_text("\n".join(cols), encoding="utf-8")
    return str(out)


def main() -> None:
    p = argparse.ArgumentParser(description="特徴量テーブル生成")
    p.add_argument("--stage", choices=["pre", "post", "both"], default="both")
    p.add_argument("--format", choices=["parquet", "csv"], default="parquet")
    p.add_argument("--out", default="ml")
    p.add_argument("--keep-no-result", action="store_true",
                   help="着順が無い行も残す（推論用）")
    p.add_argument("--with-recent-form", action="store_true",
                   help="直近調子(時系列)特徴量を付ける（既定OFF: 検証で精度悪化のため）")
    p.add_argument("--require-before-info", action="store_true",
                   help="post: 直前情報(展示)が6艇そろうレースだけに絞る（postの実効サンプル）")
    args = p.parse_args()

    stages = ["pre", "post"] if args.stage == "both" else [args.stage]
    conn = connect()
    outdir = Path(args.out)

    rf = None
    if args.with_recent_form:
        from ml.recent_form import build_recent_form
        rf = build_recent_form(conn)
        print(f"直近調子特徴量: {rf.shape[1]-2}列 / {len(rf)}行")

    for st in stages:
        df = build_features(conn, stage=st, require_result=not args.keep_no_result,
                            require_before=args.require_before_info)
        # post の直前情報カバレッジを表示（実効サンプルの把握用）
        if st == "post" and not df.empty and "exhibition" in df.columns:
            cov = df.groupby("race_id")["exhibition"].apply(lambda s: s.notna().sum() == 6)
            print(f"[post] 直前情報が6艇そろうレース: {int(cov.sum())}/{len(cov)} "
                  f"({cov.mean()*100:.1f}%)")
        if rf is not None and not df.empty:
            df = df.merge(rf, on=["race_id", "lane"], how="left")
        cols = feature_columns(df)
        assert_no_leakage(df, st)  # リーク自己検査
        nrace = df["race_id"].nunique() if not df.empty else 0
        wins = int(df["is_win"].sum()) if not df.empty else 0
        out = _save(df, cols, outdir / f"features_{st}", args.format)
        print(f"[{st}] rows={len(df)} races={nrace} wins={wins} "
              f"features={len(cols)} -> {out}")
    conn.close()


if __name__ == "__main__":
    main()
