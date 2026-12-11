# 水面読み（suimen-collector）

競艇予想・検証システム。Windows `C:\Users\saqya\suimen-collector`、実行は WSL（`/mnt/c/Users/saqya/suimen-collector`）。会話は日本語。

## 役割分担（必ず守る）
- Claude は調査・検証役。本番の判断は固定コードが機械的に行う。現時点で本番採用済みのルールは無く、`ml/paper_*.py` はすべて購入なしの前向き記録。
- Claude はその場の判断で買い目や購入を決めない。
- モデル・ルール・閾値・購入ルール（期待値閾値、1日上限、連敗停止）の変更は、変更内容とウォークフォワード検証結果を示し、ユーザーの承認を得てから反映する。承認なしに変えない。
- 検証期間で再現しない手法は採用候補にしない。報告には回収率・的中率・件数・最大ドローダウン・オッズ逆算確率との比較を含める。
- **採用基準（2026-12-12 承認）**: 事前登録した1ルールの、検証期間のレース単位ブートストラップ95%CIの下限が100%超であること。複数の条件・閾値から選ぶ場合は学習期間で選んだ1つだけを検証期間で評価する（検証期間で並べて最良を選ばない）。paper の中間報告（2〜4週）も件数ではなく回収率とCIで出す。
- 合成ドリフト（g）で再構成したオッズ由来の回収率は採用根拠にしない。単勝の歪みは判断時点オッズの実測（paper_win の前向き記録など）でのみ判定する（2026-12-12 承認、`reports/review_response_2026-12-12.md`）。
- 変更したら `reports/change_YYYY-MM-DD_<内容>.md`（承認者・日時・変更内容・ロールバック）を残し、変更前に `<file>.bak_YYYYMMDD<印>` を作る。

## 実行環境
- Python: `./.venv/bin/python3`（WSL）。Windows 側 python では動かさない。
- 長時間ジョブは `Start-Process wsl -ArgumentList 'bash','<script.sh>'` で切り離す（`analysis/run_*.sh` 経由）。
- WSL のメモリは約3〜3.8GB。全期間を一括で pandas に載せると OOM で WSL ごと落ち、収集も止まる。大きい集計は年・月単位のチャンクに分け、中間結果をファイルに出す。
- Claude 側 VM（device_bash）は RAM 約2GB・1コール180秒。lightgbm 無し。重い処理は WSL 側で。日本語ログは PowerShell だと文字化けするので VM 側で読む。
- ログにリダイレクトして裏で動かす Python は、`python3 -u` で起動するか `print(..., flush=True)` にする（付けないと出力が溜まり、kill 時に消える）。

## データ
- `suimen.db`: 本番収集DB（SQLite、約6GB、WAL）。収集中は書き込みが走るので `busy_timeout` を付けて接続する。git 管理外。ナイター場の結果が欠けやすい（下記 K 取り直し）。
- `archive/pckyotei_2011_2025.db`: 過去アーカイブ（PC-KYOTEI 由来、8.6GB）。**読み取り専用**（`mode=ro`、VM からは `mode=ro&immutable=1`）。書き換え禁止。派生データは `archive/features_*.db` に出す（WSL では `~/fb/features_base.db` のコピーを使う）。
  - オッズは2017-03〜の**確定オッズのみ**（60秒前オッズではない）。回収率は後知恵で高く出るため、帯別補正（+0.6〜4.3pt）を差し引いて判定する。
  - 学習2011-2023／検証2024-2025。詳細は `reports/archive_audit_2026-12-08.md`。
- `analysis/opendata/opendata.db`: Boatrace Open API 由来（2020〜、オッズ無し）。生データは `data/opendata/raw/`。採用はユーザー判断待ち。

## 構成
- `collector/` 公式データ取得・パース・取込（`scheduler.py` が締切連動オッズ収集。締切2分前以内を最優先、単勝・複勝は締切3分前以降60秒ごと。1ページ約10秒なので10秒間隔は不可。再起動すると当日の締切済みレースが全部バックログになる）
- `ml/` 特徴量・学習・予測（`predict.py` `trifecta.py` `kimarite.py` `forecast.py` `alerts.py`）、paper 記録（`paper_rule.py` `paper_features.py` `paper_win.py` `paper_rule_f.py` `paper_funaken.py`）。モデルは `ml/models/`（`paper/` `paper_f/`）
- `api/server.py` FastAPI（`localhost:8000`、外出先は Tailscale serve 経由）
- `frontend/index.html` SPA の元ソース
- `prod/` 本番用固定コードの骨組み（設定読込・EV閾値/1日上限/連敗停止の判定・判断ログ `prod/live.db`）。購入処理なし・`enabled:false`・自動実行に未接続。詳細は `prod/README.md`
- `analysis/` 検証スクリプト（`wf_*.py` ウォークフォワード、結果は `analysis/wf/`。アーカイブ系は `analysis/archive/`）
- ルートの `run_*.py` 各種バッチ、`start.py` 収集＋API 一発起動

## 毎日の自動実行
- タスクスケジューラ `SuimenDaily`（定時＋ログオン時2分遅延）/ `suimen_watchdog.ps1` → `daily_launch.ps1`（7〜21時以外は skip）→ `run_daily.sh`
- `run_daily.sh`:
  1. 前日〜3日前の競走成績（K）を `run_batch.py <日付> K` で取り直す（ナイター場の K は当日巡回後に公開されるため）
  2. `start.py`（収集）＋`run_alerts.py --loop`＋`run_paper.py --loop` を併走
  3. 収集終了後に `run_paper.py --summary` で突合
- ログは `daily.log` `alerts.log` `paper.log`。

## paper 記録（購入なし・前向き記録）
`run_paper.py --loop` が締切58秒前〜締切に判断し、5分ごとに突合する。各100円（仮想）。2〜4週で判定し、採用は改めて承認を得る。

| 記録 | 開始 | ルール | テーブル |
|---|---|---|---|
| paper | 12/9 | 3連単、60秒前オッズ<30 かつ 補正確率×オッズ>1.0（モデル `ml/models/paper`、`analysis/train_paper.py`） | `paper_decisions` / `paper_bets` |
| paper_f | 12/10 | paper と同じルールで補正モデルだけ舟券太郎特徴量入り（`ml/models/paper_f`、`analysis/train_paper_f.py`）。paper と並べて比較 | `paper_f_decisions` / `paper_f_bets` |
| paper_win | 12/10 | 単勝 L1W3（1号艇3倍以上）、XPOOL（3t逆算1着確率×単勝≥1.0、5・6号艇10倍以上除外） | `paper_win_decisions` / `paper_win_bets` |

- paper_f の読み込み・判断に失敗しても paper / paper_win は止めない作りを維持する。
- ルール・閾値を変える場合は「役割分担」の承認手順に従う。変更記録は `reports/change_*.md`。

## フロント編集（suimen-yomi.html）
- 配信版 `suimen-yomi.html` はバンドラ出力。本体は `<script type="__bundler/template">` 内の JSON 文字列。
- 手順: デコード → パッチ → 再エンコード。`</script` は必ず `<\/script` にエスケープ（しないと Unterminated string で起動不能）。
- 同じパッチを `frontend/index.html` にも当てる。編集後は `node --check` で構文確認。
- 編集前に `.bak_<内容>` でバックアップを取る。
- `localhost:8000` 直書き箇所（autoFetchResults, loadForecast）は `location.origin` に直す予定（スマホ/Tailscale 対応）。

## 既知の結論
- 旧「EV選別 ROI≈0.80」は確定オッズを使った後知恵。締切60秒前オッズでの WF（7/13〜12/8、1.8万R）は 0.62〜0.69。市場オッズの方がモデルより精度が高い。穴ほど悪化。
- アーカイブ長期仮説（約50条件）・舟券太郎特徴量でも、検証期間で回収率101%以上・300件以上のルールは未発見（logloss は改善）。「必勝法」前提の提案はしない。
- 2026年12月の目標: ウォークフォワード検証期間でレース単位CIの下限が100%を超えるルールを示す（12/12 に「101%以上・300件以上」から変更）。実運用確認は1月以降。
