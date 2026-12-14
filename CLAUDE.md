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
- 作業の節目（変更記録を書いた時、検証が一区切りした時、セッションを終える時）にコミットして origin へプッシュする。未コミット・未プッシュのまま放置しない。
- 検証作業の claude/* ブランチもプッシュしてよい（司令塔Museがリポジトリを直接読んでレビューするため）。
- 自動コミットはしない。コミット前に `git status` で、秘密情報・DB・収集データ・バックアップファイルが含まれていないか確認する。（コミット済み分は `auto_push.ps1`、タスク `SuimenAutoPush` が1時間ごとに保険でプッシュする。ログ `auto_push.log`）

## 実行環境
- Python: `./.venv/bin/python3`（WSL）。Windows 側 python では動かさない。
- 長時間ジョブは `Start-Process wsl -ArgumentList 'bash','<script.sh>'` で切り離す（`analysis/run_*.sh` 経由）。nohup だと終了される。
- WSL のメモリは約3〜3.8GB。全期間を一括で pandas に載せると OOM で WSL ごと落ち、収集も止まる。大きい集計は年・月単位のチャンクに分け、中間結果をファイルに出す。
- Claude 側 VM（device_bash）は RAM 約2GB・1コール180秒。lightgbm 無し。重い処理は WSL 側で。日本語ログは PowerShell だと文字化けするので VM 側で読む。
- ログにリダイレクトして裏で動かす Python は、`python3 -u` で起動するか `print(..., flush=True)` にする（付けないと出力が溜まり、kill 時に消える）。
- PowerShell から `wsl bash -c "..."` に `$` を含めると壊れる。.sh を作って呼ぶ。
- VM（device_bash）は削除不可のため SQLite 書き込みが disk I/O error になる。DB作成は $HOME で作って cp するか WSL で実行。VM は外部ネットも不可。
- odds_ts の `MAX(fetched_at)` は全走査で遅い。`ORDER BY id DESC LIMIT 1` を使う。時刻は close_at='HH:MM'(JST)、fetched_at/decided_at は UTC ISO。

## データ
- `suimen.db`: 本番収集DB（SQLite、約6GB、WAL）。収集中は書き込みが走るので `busy_timeout` を付けて接続する。git 管理外。ナイター場の結果が欠けやすい（下記 K 取り直し）。
- `archive/pckyotei_2011_2025.db`: 過去アーカイブ（PC-KYOTEI 由来、8.6GB）。**読み取り専用**（`mode=ro`、VM からは `mode=ro&immutable=1`）。書き換え禁止。派生データは `archive/features_*.db` に出す（WSL では `~/fb/features_base.db` のコピーを使う）。
  - オッズは2017-03〜の**確定オッズのみ**（60秒前オッズではない）。回収率は後知恵で高く出るため、帯別補正（+0.6〜4.3pt）を差し引いて判定する。
  - 学習2011-2023／検証2024-2025。詳細はプロジェクトライブラリの `reports/archive_audit_2026-12-08.md`（リポジトリには無い）。
- `analysis/opendata/opendata.db`: Boatrace Open API 由来（2020〜、オッズ無し）。生データは `data/opendata/raw/`。
  本番DBの結果欠落を毎朝補完（`analysis/opendata/daily_fill.py`、`analysis/opendata/run_daily_fill.sh`、タスク `SuimenOpendataFill` 06:30。7〜22時に遅れて起動したら確認のみ。ログ `analysis/opendata/fill_logs/run.log`）。
- `data/manshu.db`: 万舟率（3連単1万円以上）集計。`analysis/manshu/build_manshu.py` で毎回作り直し（入力 〜2019 features_base / 2020〜 opendata / 当日 suimen.db）。
- `data/lab.db`: /lab 用。`analysis/lab/build_lab.py`（manshu.db を使うので後に実行）。
- manshu.db・lab.db は run_daily_fill.sh の最後で毎朝再生成。派生DBなので壊れても作り直せばよい。
- `racer` / `racer_course_stats` は最新1期のみ（2026後期）。過去レースの特徴量に使うと未来が漏れる。WF・アーカイブ検証では `build_features(asof_racer=True)` を使う（12/12時点で worktree `claude/friendly-blackwell-7098ca` のみ、main 未反映）。

## 構成
- `collector/` 公式データ取得・パース・取込（`scheduler.py` が締切連動オッズ収集。締切2分前以内を最優先、単勝・複勝は締切3分前以降60秒ごと。2連単/2連複は締切3.5〜2.5分前に必ず1回（12/14起動分から、変更記録 reports/change_2026-12-13_pre2tf_timing.md）。2連単/2連複は締切4.5〜2.5分前に1回、手が空いた巡のみ（12/11追加）。展示は締切25分前から、結果ページ（`parse_result.py`）は締切4〜40分後に取得（当日の K は日中に出ないため）。1ページ約10秒なので10秒間隔は不可。再起動すると当日の締切済みレースが全部バックログになる）
- `ml/` 特徴量・学習・予測（`predict.py` `trifecta.py` `kimarite.py` `forecast.py` `alerts.py`）、paper 記録（`paper_rule.py` `paper_win.py` `paper_rule_f.py`、特徴量 `paper_features.py` `paper_funaken.py`）。モデルは `ml/models/`（`model_pre.txt` `model_post.txt` ＝表示・通知用1着確率、`paper/` `paper_f/` ＝paper記録用）。
  `ml/predict.py` は呼ぶたびにモデルを読むので、ファイル差し替えは稼働中のAPI・通知に即反映される。2026-12-10 pre/post を学び直し版に差し替え済み（`reports/change_2026-12-10_post_model.md`、旧版は `.bak_20261210`）。
- AI万舟率（表示専用）: `ml/models_manshu/manshu_{pre,post}`、特徴 `ml/manshu_feats.py`（学習と本番で共通）、推論 `ml/manshu_ai.py`、`GET /m/manshu_ai`。
- `api/server.py` FastAPI（`localhost:8000`、外出先は Tailscale serve 経由）。2026-12-10から収集とは別に24時間稼働（`run_api.sh`、タスク `SuimenApi` が10分ごとに死活確認）。再起動は `analysis/restart_api.sh`。画面は `/pc`（直前用、**今後の画面改修はここを基準**。`frontend/pc.html` + `api/mobile.py`）と `/lab`（分析用、`frontend/lab.html` + `api/lab.py`）。
  2026-12-14 から `/` は /pc と同じ画面（Tailscale のルート）。`/m` は `/` へ転送、旧PC版 suimen-yomi.html と /docs 等は非公開（`reports/change_2026-12-14_site_root_pc.md`）。/pc が使う `/m/...` `/lab/api/...` の API は残す。
- `frontend/index.html` 旧SPA（suimen-yomi.html）の元ソース。新機能は足さない
- `prod/` 本番用固定コードの骨組み（設定読込・EV閾値/1日上限/連敗停止の判定・判断ログ `prod/live.db`）。購入処理なし・`enabled:false`・自動実行に未接続。詳細は `prod/README.md`
- `.claude/` Claude の道具。`settings.json`＋`hooks/guard.js` が DB・アーカイブ・封印文書（prereg/seal）・`alert_config.json` の編集と削除を止め、`ml/paper_*.py`・`run_paper*.py`・`ml/models/**`・`prod/**` の編集と master への push は毎回確認になる（テスト `node .claude/hooks/test_guard.js`）。スキルは `skills/`（backtest-verify・collect-race-data・paper-record・site-check・claude-maint）。週1点検 `/claude-maint`、手順 `ops/claude/update_routine.md`、記録 `reports/claude_maint/`
- `analysis/` 検証スクリプト（`wf_*.py` ウォークフォワード、結果は `analysis/wf/`。アーカイブ系は `analysis/archive/`）
- ルートの `run_*.py` 各種バッチ、`start.py` 収集＋API 一発起動

## 毎日の自動実行
| タスク | 間隔 | 役割 |
|---|---|---|
| SuimenDaily | 定時＋ログオン時2分遅延 | daily_launch.ps1（7〜21時以外skip）→ run_daily.sh |
| SuimenWatchdog | 20分 | suimen_watchdog.ps1。run_daily.sh が居なければ再起動（port 8000 では判定しない） |
| SuimenApi | ログオン＋10分 | API(8000) 無応答なら run_api.sh 起動。ログ api.log / api_keeper.log |
| SuimenHealth | 9:30〜21:00 30分 | monitor/health_check.py（読取のみ）。状態変化時のみ Discord 通知 |
| SuimenOpendataFill | 06:30 | 結果補完 → manshu.db → lab.db |

- `run_daily.sh`:
  1. 前日〜3日前の競走成績（K）を `run_batch.py <日付> K` で取り直す（ナイター場の K は当日巡回後に公開されるため）
  2. `NO_API=1 start.py`（収集のみ。APIは run_api.sh）＋`run_alerts.py --loop`＋`run_paper.py --loop` を併走
     - `run_alerts.py`（注目通知、案A 2026-12-11〜）: 「妙味/乖離」「本命妙味」は停止、「大荒れ予感」と paperルール該当レース（締切直前〜直後）を Discord に通知。状態 `alerts_paper_state.json`。
  3. 収集終了後に `run_paper.py --summary` で突合
- ログは `daily.log` `alerts.log` `paper.log`。

## paper 記録（購入なし・前向き記録）
`run_paper.py --loop` が締切58秒前〜締切に判断し、5分ごとに突合する。各100円（仮想）。2〜4週で回収率とレース単位CIで判定し（件数基準ではない）、採用は改めて承認を得る。

| 記録 | 開始 | ルール | テーブル |
|---|---|---|---|
| paper | 12/9 | 3連単、60秒前オッズ<30 かつ 補正確率×オッズ>1.0（モデル `ml/models/paper`、`analysis/train_paper.py`） | `paper_decisions` / `paper_bets` |
| paper_f | 12/10 | paper と同じルールで補正モデルだけ舟券太郎特徴量入り（`ml/models/paper_f`、`analysis/train_paper_f.py`）。paper と並べて比較 | `paper_f_decisions` / `paper_f_bets` |
| paper_win | 12/10 | 単勝 L1W3（1号艇3倍以上）、XPOOL（3t逆算1着確率×単勝≥1.0、5・6号艇10倍以上除外） | `paper_win_decisions` / `paper_win_bets` |
| TMQ-150 | 12/13 | 2連複 cross-pool（封印済み事前登録 `reports/prereg_tmq150_2026-12-12.md`）。p_−(ab)×(O^Q−0.1)≥1.08、3t 60秒前×2f 4.5〜2.5分前・時刻差150秒以内。判定は5,000点到達時に1回だけ（途中で回収率を判定しない） | `paper_tmq_decisions` / `paper_tmq_bets` |

- paper_f の読み込み・判断に失敗しても paper / paper_win は止めない作りを維持する。
- ルール・閾値を変える場合は「役割分担」の承認手順に従う。変更記録は `reports/change_*.md`。

## フロント編集
- 新規・改修は `frontend/pc.html`（素のHTML、直接編集）。編集前 `.bak_YYYYMMDD<印>`、後で `/pc` が200か確認。
- 旧PC版 `suimen-yomi.html` を触る場合のみ以下（バンドラ出力）:
- 配信版 `suimen-yomi.html` はバンドラ出力。本体は `<script type="__bundler/template">` 内の JSON 文字列。
- 手順: デコード → パッチ → 再エンコード。`</script` は必ず `<\/script` にエスケープ（しないと Unterminated string で起動不能）。
- 同じパッチを `frontend/index.html` にも当てる。編集後は `node --check` で構文確認。
- 編集前に `.bak_<内容>` でバックアップを取る。
- `localhost:8000` 直書きは旧版（index.html 4か所、suimen-yomi.html 1か所）に残存。pc.html は無し。

## 既知の結論
- 旧「EV選別 ROI≈0.80」は確定オッズを使った後知恵。締切60秒前オッズでの WF（7/13〜12/8、1.8万R）は 0.62〜0.69。市場オッズの方がモデルより精度が高い。穴ほど悪化。
- アーカイブ長期仮説（約50条件）・舟券太郎特徴量でも、検証期間で回収率101%以上・300件以上のルールは未発見（logloss は改善）。「必勝法」前提の提案はしない。
- 12/12 外部レビュー（`reports/review_response_2026-12-12.md`）: 単勝 L1≥5 の151%・XP EV≥1.3 の169% は合成ドリフト由来で撤回。step2 3連単 109%（paper のルール）は18通りからの事後選択で CI下限82%、新基準で不合格（paper 記録は事前登録どおり継続）。
- 2026年12月の目標: ウォークフォワード検証期間でレース単位CIの下限が100%を超えるルールを示す（12/12 に「101%以上・300件以上」から変更）。実運用確認は1月以降。
