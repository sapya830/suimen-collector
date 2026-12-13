# 変更記録: Claude 環境の整備（hooks・permissions・スキル・定期点検）

- 日時: 2026-12-13（JST）
- 承認者: saku（整備案を推奨どおり承認、2026-12-13 23:07。master 反映は改めて承認）
- ブランチ: `claude/project-thread-psh41g`（別スレッドの草案 `claude/project-thread-lf11md` 7445b8d の使える部分を取り込み、1本に統合）
- 影響しないもの: 収集（collector/・scheduler）、paper 記録（ml/paper_*.py・run_paper*.py・テーブル）、TMQ-150・COMBO-Q8 の封印文書とルール、DB。いずれも書き換えていない。

## 変更内容
| ファイル | 内容 |
|---|---|
| `.claude/settings.json`（新規） | permissions。deny: `archive/**`、`*.db`／`-wal`／`-shm`、`reports/prereg_*.md`・`reports/seal_*.md` の編集、`alert_config.json`・`.env` の編集、`.env` の読み取り。ask: `ml/paper_*.py`・`run_paper*.py`・`ml/models/**`・`prod/**` の編集、master への push、`git reset --hard`、`rm -rf`、`Remove-Item -Recurse`。PreToolUse hook に guard.js を登録 |
| `.claude/hooks/guard.js`（新規） | PreToolUse。上の保護対象への Edit/Write、sqlite での suimen.db／アーカイブへの書き込み SQL（`mode=ro` は通す）、保護対象の削除・移動・上書きコピー・リダイレクト、master への強制プッシュを止める（exit 2）。既存の prereg は止め、新規・draft は通す。`archive/features_*` と `analysis/archive/` は対象外。worktree・WSL パスも本体と同じに扱う |
| `.claude/hooks/test_guard.js`（新規） | guard の回帰テスト 27件 |
| `.claude/skills/backtest-verify/` | 採用基準（学習期間で1ルール、検証期間 CI 下限>100%）、リーク防止、報告項目。アカウントスキル kyotei-research の内容を統合 |
| `.claude/skills/collect-race-data/` | 稼働確認（読み取り）と K 取り直し・Open API 補完の手順。手動起動のみ。health_check.py は手で実行しない（通知状態を上書きするため） |
| `.claude/skills/paper-record/` | `paper_report.py`（suimen.db を mode=ro、settle しない）で回収率・レース単位CI・最大DD。封印2件は件数のみ。手動起動のみ |
| `.claude/skills/site-check/` | /pc・/lab の改修前後の確認 |
| `.claude/skills/claude-maint/` | 週1点検。`maint_check.js` が `reports/claude_maint/YYYY-MM-DD.md` を作る。手動起動のみ |
| `ops/claude/update_routine.md`（新規） | 週1・月1の手順、自動更新設定、戻し方、採用中一覧 |
| `CLAUDE.md` | 構成に `.claude/` の1行を追加（93→94行） |
| `~/.claude/settings.json`（個人設定、リポジトリ外） | `autoUpdatesChannel: latest→stable`、`minimumVersion: 2.1.345` を追加 |

草案ブランチから取り込まなかったもの: `guard.py`（Python。cloud スレッドや Windows で `python` の有無に左右されるため Node 版に統一し、git reset --hard・seal・draft 例外・worktree パスの考え方を取り込み）、`weekly_check.ps1`（`health_check.py` を実行して通知状態を上書きするため。Node 版に置換）、`ops/claude/snapshot.json`・`update_log.md`（記録は `reports/claude_maint/` に一本化）、`reports/claude_setup_plan_2026-12-13.md`（草案、この記録で置換）。

## 検証
- `node .claude/hooks/test_guard.js` → 27/27 ok
- 実セッション（`claude -p`）で `rm -f archive/...` が hook で止まることを確認。settings 読み込みの警告なし
- `paper_report.py`（WSL）: paper 72R 135.9% CI[42.6%,260.4%]、paper_f 151R 106.1% CI[61.1%,155.2%]、paper_win L1W3 49R 85.9%、XPOOL 330R 77.6% CI[59.8%,98.6%]、TMQ-150 26件（回収率は出さない）
- `maint_check.js` → `reports/claude_maint/2026-12-13.md`、NG 0

## バックアップ
- `CLAUDE.md.bak_20261213c`、`~/.claude/settings.json.bak_20261213c`（git 管理外）

## ロールバック
- リポジトリ: このコミットを `git revert`。hooks だけ外す場合は `.claude/settings.json` の `hooks` を削除
- 個人設定: `copy %USERPROFILE%\.claude\settings.json.bak_20261213c %USERPROFILE%\.claude\settings.json`
