# 変更記録 2026-12-10：Open API 日次補完の自動実行と K 取り直しのロック対策

- 承認者：saku（プロジェクトスレッドで「承認」、2026-12-10 10:41 JST）
- 実施：Claude

## 変更1：日次補完タスク SuimenOpendataFill（毎日 06:30）
- 内容：`analysis/opendata/run_daily_fill.sh --apply` → `daily_fill.py`。直近3日分の Open API を取得・opendata.db に取込し、本番 suimen.db に結果・直前情報が無いレースだけ追加（既存行は上書きしない）。7〜22時に遅れて起動した場合は確認のみ。
- 事前確認（12/3〜12/9、書き込みなし）：補完対象0件、両方にある1,007レースで1着艇・3連単払戻とも100%一致。所要約4.5分。
- ログ：`analysis/opendata/fill_logs/run.log`、`daily_fill.log`。取消用：`fill_logs/filled_<日時>.json`。
- ロールバック：`Unregister-ScheduledTask SuimenOpendataFill`。追加分は filled_*.json の race_id で DELETE。

## 変更2：run_batch.py に busy_timeout=120秒
- 原因：12/10 9:20 の K 取り直し3回が "database is locked" で失敗。
- バックアップ：run_batch.py.bak_20261210lock。ロールバック：cp で戻す。

## 影響
購入ルール・paper・モデルは変更なし。
