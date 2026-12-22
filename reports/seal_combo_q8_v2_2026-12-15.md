# 封印記録 COMBO-Q8 v2（2026-12-22）

- 封印：2026-12-22（JST）。封印時刻は、このファイルと v2 封印文書を `reports/` に追加したコミットの時刻とする
- 承認：saku（いずれも司令塔経由）
  - 2026-12-22 10:50 JST 条件付き承認「12/21を集計して、20%以下なら封印まで進めて」
  - 2026-12-22 11:45 JST 今回限りの封印の許可「今回の封印だけ許可して進めて」
  - 2026-12-22 12:19 JST 方法の決裁：権限設定は変えず、社長自身がファイルを置いてコミット・プッシュする
- 封印文書：`reports/prereg_combo_q8_v2_2026-12-15.md`（照合済み草案 `reports/draft_combo_q8_v2_2026-12-15.md` の a5a5931 版から、3行目の状態行だけを書き換え。それ以外の本文は同一）
- 置き換え：v1（`reports/prereg_combo_q8_2026-12-13.md`、`reports/seal_combo_q8_2026-12-13.md`）は変更せず、v2 で置き換えた記録として残す
- 外部の時刻証明：このファイルを含むコミットを GitHub（origin）にプッシュした時刻

## 封印の根拠（欠測率の実測。回収率・的中率は計算していない）
集計は `analysis/review/combo_q8_v2_missing_daily.py`（最終変更 6618b44）で、`suimen.db` を読み取り専用で数えた。
- 12/21：対象 144R、除外 6R、4.2%（条件の 20% 以下を満たした）
- 開催6日通算（12/16〜12/21）：936R、除外 91R、9.7%
  - 12/16〜12/20 の5日：792R、除外 85R、10.7%（照合 `muse-bridge/results/013-result.md`）
- Phase 1 の開始条件（Phase 0b の欠測率が 20% 以下であること）は封印後も維持する（saku 2026-12-16 決定）

## SHA-256（封印文書と草案）
```
244d721eab356a80f1961eec237562581c9efee1b2e9c5842b78d35170ba13c1  reports/prereg_combo_q8_v2_2026-12-15.md
071f0b953103ef0d9d1b62ec27c056c2d6ea8e76cce2d656b724ec6a3d850196  reports/draft_combo_q8_v2_2026-12-15.md（ブランチ claude/pre2tf-tally-1215、a5a5931）
```

## SHA-256（要素C：固定したモデル。v1 の封印記録と一致）
```
bb37d535103fbc2ba975776dad77a01603887d1336f077e6695d01a2efc5c679  ml/models/combo_q8/model_post.txt
79159462c8e31ff7bfd72bb36df946826b539867b71a03b4542b55be5332839c  ml/models/combo_q8/features_post.json
ecdc772d4acfe4c9dce112b4ec368e536aa6cc46240959e3ef256f03420e6280  ml/models/combo_q8/calibrator_post.pkl
```

## SHA-256（現行の記録コード。v1 の実装のまま）
```
d30284c77427b86d2a8571256a61f2d12d9c63d74ed5b3173c41782d13e78521  ml/paper_combo_q8.py
5b5c9e85c01ea5404e51241731f825a3846c2ca66fb52766221663cccc5afb1a  run_paper_combo_q8.py
```
- v2 の定義（封印文書 §B）を実装する記録コードの変更は、封印文書 §F-2 のとおり別に承認を得てから行う。変更後のハッシュはその変更記録に残す。

## 封印後に決まるもの
封印文書 §F の手順どおり。v2 の数え始めは、v2 のコードが本番で動き始めた日（§C）。λ、Δb、α、β、T、θ、N_g は Phase 0b の終わりに `params_combo_q8.json` とハッシュを記録して凍結する。Phase 1 の開始は改めて承認を得る。
