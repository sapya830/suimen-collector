# Claude 環境の定期アップデート手順

対象: Claude Code 本体、claude.ai アカウントのスキル・プラグイン、公式マーケットプレイス、リポジトリ内の `.claude/`（skills / agents / hooks / settings.json）と CLAUDE.md。
収集・paper・封印ルールには触れない。この手順で入れ替えるのは Claude の道具だけ。

## 週1回（日曜、15分）
1. `powershell -ExecutionPolicy Bypass -File ops\claude\weekly_check.ps1` を実行する。版、前回からの変化（アカウントスキル・公式プラグイン・プロジェクト設定）、回帰確認（/pc・/lab・health_check）が `update_log.md` に1件追記される。
2. ターミナルの Claude Code で `/changelog` を開き、前回以降の版の破壊的変更・新機能だけを拾って manual 欄に書く。
3. 「official marketplace plugins changed」に、使っているプラグイン（下記「採用中」）が出たら、そのフォルダの hooks / .mcp.json / scripts の差分を読む。見ずに有効化を続けない。
4. 回帰確認が NG なら、更新が原因かを切り分ける（版を戻す判断は下記「戻し方」）。
5. 記録をコミットして push する（作業ブランチ）。

## 月1回（第1日曜、週次に追加して20分）
- `weekly_check.ps1 -Monthly` で実行し、Claude Code セッションで `/doctor` を開く。未使用スキル・MCP・プラグイン、CLAUDE.md の肥大化（200行以内）を確認して manual 欄に書く。
- スキル・CLAUDE.md・プロジェクト指示の古い記述を1件だけ直す（日付を入れる）。

## 自動更新の設定（2026-12-13 時点）
- インストール: native（`C:\Users\saqya\.local\bin\claude.exe`）、WSL 側には Claude Code なし。
- `autoUpdatesChannel: latest`（`~/.claude/settings.json`）。デスクトップアプリのセッション内では `DISABLE_AUTOUPDATER=1` がアプリにより設定され、アプリが版を管理する。ターミナル起動の `claude` は自動更新される。
- 公式マーケットプレイス（claude-plugins-official）は自動更新。アカウントのスキル・プラグインは claude.ai 側の変更が自動同期される。
- 安定優先にするなら `autoUpdatesChannel: stable`（約1週間遅れ）へ。切替はユーザー承認後。

## 戻し方
- Claude Code: `autoUpdatesChannel` を `stable` に、または版を固定（`claude install <version>`）。
- プロジェクト設定: `git revert` で `.claude/` の変更を戻す。hooks が誤ってブロックするときは `.claude/settings.json` の `hooks` を外す（変更記録を残す）。
- プラグイン: claude.ai の Customize からその1件を無効化。

## 採用中（変えたらここを更新）
- プロジェクトスキル: collect-race-data（手動起動のみ）、paper-record、backtest-verify、site-check
- サブエージェント: status-checker / script-fixer / analyst
- フック: `.claude/hooks/guard.py`（PreToolUse）
- アカウント自作スキル: kyotei-research、chat-organizer、device-automation-runner
