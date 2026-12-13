# Claude 環境の定期アップデート手順（2026-12-13 承認）

対象: Claude Code 本体、claude.ai アカウントのスキル・プラグイン、公式マーケットプレイス、リポジトリ内の `.claude/`（skills / agents / hooks / settings.json）と CLAUDE.md。
収集・paper・封印ルールには触れない。この手順で入れ替えるのは Claude の道具だけ。

## 週1回（日曜、15分）: `/claude-maint`
1. Claude Code セッションで `/claude-maint` を起動する（手動のみ）。中で `node .claude/skills/claude-maint/maint_check.js` が走り、`reports/claude_maint/YYYY-MM-DD.md` に記録が1件できる。
   - 版・自動更新の結果・更新チャンネル
   - 前回の版より新しい CHANGELOG の抜粋（取れない時は `/changelog`）
   - マーケットプレイス・スキルの状況、`.claude`・CLAUDE.md の7日分の変更
   - 回帰確認: /pc・/lab・/m の応答、hooks テスト（`node .claude/hooks/test_guard.js`）、主要スクリプトの構文、収集プロセス数
2. 破壊的変更（hooks・permissions・skills・サブエージェント・自動更新まわり）だけ拾って「6. 判断・対応」に書く。
3. claude.ai のプラグインが増えていたら、中身（hooks / .mcp.json / scripts）を読んでから残すか決める。
4. 回帰確認が NG なら更新が原因か切り分ける（下の「戻し方」）。
5. 記録をコミットして push する（作業ブランチ）。

## 月1回（第1日曜、追加5分）
- `/doctor` を開き、未使用スキル・MCP・プラグイン、CLAUDE.md の肥大化（200行以内）を確認して記録に書く。
- スキル・CLAUDE.md・プロジェクト指示の古い記述を1件だけ直す（日付を入れる）。

## 自動更新の設定（2026-12-13 時点）
- インストール: native（`C:\Users\saqya\.local\bin\claude.exe`）。WSL 側には Claude Code なし。
- `~/.claude/settings.json`: `autoUpdatesChannel: "stable"`（約1週間遅れ）、`minimumVersion: "2.1.345"`（stable 切替時の版戻りを防ぐ）。変更前は `settings.json.bak_20261213c`。
- `~/.claude.json` の旧設定 `autoUpdates:false` は native では無視される（`autoUpdatesProtectedForNative:true`）。
- デスクトップアプリ内のセッションではアプリが版を管理する。ターミナル起動の `claude` は上の設定で自動更新される。
- 公式マーケットプレイス（claude-plugins-official）は自動更新。アカウントのスキル・プラグインは claude.ai 側の変更が自動同期される。

## 戻し方
- Claude Code: `latest` へ戻すなら `autoUpdatesChannel` を変える。版の固定は `claude install <version>`。
- プロジェクト設定: `git revert` で `.claude/` の変更を戻す。hooks が誤って止めるときは `.claude/settings.json` の `hooks` を外し、変更記録を残す。
- プラグイン: claude.ai の設定からその1件を無効化。

## 採用中（変えたらここを更新）
- プロジェクトスキル: backtest-verify、collect-race-data（手動のみ）、paper-record（手動のみ）、site-check、claude-maint（手動のみ）
- サブエージェント: status-checker / script-fixer / analyst
- フック: `.claude/hooks/guard.js`（PreToolUse、Node）。テスト `.claude/hooks/test_guard.js`
- claude.ai プラグイン: claude-md-management、claude-code-setup、feature-dev、skill-creator、data、engineering
- アカウント自作スキル: chat-organizer、device-automation-runner（kyotei-research は backtest-verify に統合したので無効化してよい）
