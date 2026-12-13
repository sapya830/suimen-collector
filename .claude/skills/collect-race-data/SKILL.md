---
name: collect-race-data
description: 収集（suimen.db）の稼働確認・欠落した競走成績(K)の取り直し・Open API 補完の手順。「収集止まってる？」「結果が欠けてる」「K を取り直して」のときに使う。取り直しは DB に書くので手動起動のみ。
disable-model-invocation: true
---

# 収集データの確認と取り直し

前提は CLAUDE.md（実行は WSL の `./.venv/bin/python3`、PowerShell から `$` 入りの `wsl bash -c` は使わず .sh 経由）。

## 1. 確認（読み取りのみ。まずここだけ）
- 見張りの結果は `tail -20 monitor/health.log` で読む（SuimenHealth が30分ごとに書く）。`monitor/health_check.py` を手で実行しない（`health_last.json` を上書きし、次の異常通知が出なくなることがある）。
- プロセス: `pgrep -af 'start.py|run_paper.py|run_alerts.py'`
- 最新取得: `odds_ts` は `ORDER BY id DESC LIMIT 1`（`MAX(fetched_at)` は全走査で遅い）。fetched_at は UTC、close_at は JST。
- ログは末尾20行だけ: `tail -20 daily.log`、`tail -20 analysis/opendata/fill_logs/run.log`
- 正常なら1行で報告。異常時だけ詳細。

## 2. 取り直し（ユーザーが明示したときだけ）
- 競走成績: `./.venv/bin/python3 -u run_batch.py <YYYY-MM-DD> K`（期間は `<開始> <終了>`）。ナイター場の K は当日巡回後に出るため、前日〜3日前は run_daily.sh が毎朝自動で取り直す。手動はそれ以前の欠落のみ。
- Open API 補完: `bash analysis/opendata/run_daily_fill.sh`（manshu.db・lab.db も作り直す）。
- 実行前に対象日と件数を示し、実行後に件数の差だけ報告する。

## しないこと
- `scheduler.py` の取得タイミング・間隔を変えない（変更は承認と `reports/change_*.md` が必要。1ページ約10秒なので10秒間隔は不可）。
- 収集を止める・再起動する操作は確認を取ってから（再起動すると当日の締切済みレースが全部バックログになる）。
- `archive/pckyotei_2011_2025.db` は読み取り専用。
