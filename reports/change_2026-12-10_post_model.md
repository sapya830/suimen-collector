# 変更記録: post(展示後)1着確率モデルの差し替え（2026-12-10）

- 承認: saku（2026-12-10 11:14 JST、プロジェクトスレッドで「OK」）
- 実施: Claude、2026-12-10 11:16 JST（`analysis/apply_post_model_20261210.py`）
- 検証: `reports/wf_post_retrain_2026-12-10.md`（学習2026-01〜08／検証10/1〜12/9 9,703R。勝者logloss 1.408→1.213、3艇以上同値 39.5%→0%、市場60秒前は1.177）

## 変更内容
- `ml/models/model_post.txt` / `features_post.json`: 学び直し版（`analysis/wf/post_retrain/model/`）に差し替え
- `ml/models/calibrator_post.pkl`: 恒等（補正なし）。isotonic を [0,1]→[0,1] で学習したもの
- `ml/models/metrics_post.json`: 新モデルの検証値
- 購入ルール・閾値・paper系モデル（ml/models/paper, paper_f）は変更なし

## 影響
- `ml/predict.py` は呼ぶたびにモデルを読み込むため、稼働中の API・alerts にも即時反映。/m のAI確率・候補、注目通知、AI本線の記録(forecast)が変わる。12/10 11:16以前と以後で forecast の比較に注意。

## ロールバック
- `ml/models/{model_post.txt,calibrator_post.pkl,features_post.json,metrics_post.json}.bak_20261210` を元の名前に戻す

---
# 追記: pre(展示前)モデルの差し替え（2026-12-10）

- 承認: saku（2026-12-10 11:40 JST、「差し替えて」）
- 実施: Claude、11:42 JST頃（`analysis/apply_pre_model_20261210.py`）
- 検証: `reports/wf_pre_retrain_2026-12-10.md`（検証10/1〜12/9 9,832R。勝者logloss 1.238→1.219、市場60秒前は1.177。回収率は差なし）
- 変更: `ml/models/model_pre.txt` / `features_pre.json` を学び直し版に、`calibrator_pre.pkl` を恒等（補正なし）に、`metrics_pre.json` を新しい検証値に
- 影響: 即時反映（predict.py は毎回モデルを読み込む）。/m の展示前のAI確率、注目通知（--stage pre）、AI本線の記録。paper系（ml/models/paper, paper_f）は変更なし
- ロールバック: `ml/models/{model_pre.txt,calibrator_pre.pkl,features_pre.json,metrics_pre.json}.bak_20261210` を戻す
