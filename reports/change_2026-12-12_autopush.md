# 2026-12-12 Git 自動プッシュ設定

- 承認者: ユーザー（指示書 boatrace-git-autopush-setup-2026-12-12.md、作成: 司令塔Muse）
- 日時: 2026-12-12 12:49 JST

## 変更内容
- CLAUDE.md「役割分担」に、節目のコミット＆プッシュ運用を追記。
- `auto_push.ps1` を追加。master と claude/* のコミット済み分だけを origin へプッシュする（add/commit/stash/checkout、force なし。失敗時はリトライしない）。
- タスク `SuimenAutoPush` を登録（毎時17分、ログオン中のみ、`run_hidden.vbs` 経由）。
- ログ: `auto_push.log`（git 管理外）。失敗の通知はしないので、ログの FAIL 行で確認する。
- 本番コード・購入ルール・閾値は変更なし。

## ロールバック
- `Unregister-ScheduledTask -TaskName SuimenAutoPush -Confirm:$false`
- `auto_push.ps1` を削除し、CLAUDE.md の追記コミット（03152e0）を revert する。

## 追記: .gitignore（ユーザー承認）
- alerts_paper_state.json、data/series_cache.json、analysis/opendata/fill_logs/、analysis/wf/raceresult_sample_*.html を管理外に追加。
- ロールバック: `.gitignore.bak_20261212` に戻す。
