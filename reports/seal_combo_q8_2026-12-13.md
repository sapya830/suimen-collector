# 封印記録 COMBO-Q8（2026-12-13）

- 封印：2026-12-13 23:02 JST（コミット 00357bc。封印時刻の表記だけを直した版を次のコミットで記録）
- 承認：saku 2026-12-13 23:00 JST（司令塔経由「COMBO-Q8の封印とPhase 0記録開始を承認します」）
- 封印文書：`reports/prereg_combo_q8_2026-12-13.md`（承認された草案 35f369e から、1行目の題名と3行目の状態だけを書き換え。本文 §0〜§7 は同一）
- Phase 0 の記録開始日：2026-12-15（JST の開催日）
- 外部の時刻証明：このファイルを含むコミットを GitHub（origin）にプッシュした時刻

## SHA-256（封印文書と付属ファイル）
```
a9ca456f34a4ccfceac0d7543813670dcc41bd99a9faf517c87e628624eb91a5  reports/prereg_combo_q8_2026-12-13.md
3e440bdef220cc0f836e3d58308dd013c00bd6338c4902812abb33b1665272b0  analysis/prereg/combo_q8/maxt_null_sim.py
d0be26cc850c2f41ee9b08d838314949e56e3749ad05a36255b9774c995ac681  analysis/prereg/combo_q8/snapshot_inventory.py
0add65030e9f9247ae41d136717ff9fc18b76eb9e302e0836f69cc95202f304d  analysis/prereg/combo_q8/snapshot_inventory_2026-12-13.tsv
```

## SHA-256（要素C：固定したモデルと、予測に使うコード）
モデルは本番の `ml/models/` から `ml/models/combo_q8/` に複製して固定した（本番表示用のモデルを将来差し替えても影響しない）。`model_post.txt` は大きいため git 管理外で、ハッシュだけをここに残す。
```
bb37d535103fbc2ba975776dad77a01603887d1336f077e6695d01a2efc5c679  ml/models/combo_q8/model_post.txt
79159462c8e31ff7bfd72bb36df946826b539867b71a03b4542b55be5332839c  ml/models/combo_q8/features_post.json
ecdc772d4acfe4c9dce112b4ec368e536aa6cc46240959e3ef256f03420e6280  ml/models/combo_q8/calibrator_post.pkl
faae5e247d7b46e0861a309f0019aee2a70ff3999d57b0281c88e70fd62c1196  ml/features.py
3d30a75dcfaa08da59b2ae5dbb5fec2b6f412da43c96ad2d2fa3283e118ee64f  ml/predict.py
e27c1756aac2f3ea2284ce8310efc2c8d31c645c8d048d3ff8d2905630405f1a  ml/trifecta.py
```
- ml/features.py・ml/predict.py・ml/trifecta.py は本番表示と共有している。評価が終わるまでにこれらが変わった場合は、記録プロセスがレースごとに保存するハッシュ（`combo_q8_snap.code_sha`）で検出し、逸脱ログ `reports/combo_q8_deviations.md` に記録する。

## 封印後に決まるもの（封印文書 §3 の手順で機械的に決める）
λ、Δb、α、β、T、θ、N_g。Phase 0b の終わりに `params_combo_q8.json` とハッシュを記録して凍結する。Phase 1 の開始は改めて承認を得る。
