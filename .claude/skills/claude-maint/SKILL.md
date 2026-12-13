---
name: claude-maint
description: Claude 環境の週1回点検（Claude Code の版と変更履歴、プラグイン・スキルの変化と中身確認、.claude 設定の差分、代表タスクの回帰確認）を行い、reports/claude_maint/ に記録する。月の第1週は /doctor も行う。
disable-model-invocation: true
---

# Claude 環境の週1回点検

手順の全体は `ops/claude/update_routine.md`。収集・paper・封印ルールには触れない（入れ替えるのは Claude の道具だけ）。

## 1. 自動で集める（読み取りのみ。書くのは記録ファイルだけ）
Windows 側、リポジトリ直下で:
```
node .claude/skills/claude-maint/maint_check.js
```
- `reports/claude_maint/YYYY-MM-DD.md` に、版・自動更新・更新チャンネル、前回版以降の CHANGELOG 抜粋、マーケットプレイス／スキルの状況、`.claude`・CLAUDE.md の7日分の変更、回帰確認（/pc・/lab・/m の応答、hooks テスト、主要スクリプトの構文、収集プロセス数）が入る。
- `monitor/health_check.py` は実行しない（`health_last.json` を上書きして通知を止めることがあるため）。

## 2. セッションで確認して記録の「6. 判断・対応」に書く
1. CHANGELOG 抜粋（取れなければユーザーに `/changelog` を開いてもらう）から、hooks・permissions・skills・サブエージェント・自動更新に関わる破壊的変更だけ拾う。
2. `ListPlugins` で claude.ai アカウントのプラグイン数を見る（2026-12-13 時点の採用は6個: claude-md-management、claude-code-setup、feature-dev、skill-creator、data、engineering）。増えていたら中身（hooks / .mcp.json / scripts）を読んでから残すか決める。読まずに有効のままにしない。
3. 回帰確認に NG があれば、更新が原因か切り分ける。戻し方は `ops/claude/update_routine.md`。
4. 月の第1週は、ユーザーに `/doctor` を開いてもらい（未使用スキル・MCP・プラグイン、CLAUDE.md の肥大化）、結果を書く。

## 3. 報告とコミット
- 正常なら1行（版、NG 0、対応なし）。異常時だけ詳細。
- 記録ファイルを作業ブランチでコミット・プッシュする。設定を変える場合は承認を取り、`reports/change_*.md` を残す。
