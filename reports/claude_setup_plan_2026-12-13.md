# Claude 環境の棚卸しと整備案（2026-12-13）

作業ブランチ `claude/project-thread-lf11md`。master 未反映。収集・paper・封印済み文書・モデルには触れていない。

## 1. 棚卸し（2026-12-13 23:10 JST 時点）

| 項目 | 状態 |
|---|---|
| Claude Code | 2.1.345、native installer（Windows、`C:\Users\saqya\.local\bin\claude.exe`）。WSL 側には Claude Code も `~/.claude` も無い |
| 更新 | 最終更新 12/11 に 2.1.210 → 2.1.345（成功）。`autoUpdatesChannel: latest`。デスクトップアプリのセッション内は `DISABLE_AUTOUPDATER=1`（アプリが設定、ユーザー環境変数には無し）なのでアプリが版を管理。ターミナル起動なら自動更新 |
| `claude doctor` | 問題なし（API 196ms、サインイン正常） |
| 個人スキル `~/.claude/skills/` | 自作なし。claude.ai 同期分 26本（`skills/synced/`）: Anthropic 例 23本＋自作3本（kyotei-research、chat-organizer、device-automation-runner） |
| プロジェクトスキル `.claude/skills/` | なし（今回の草案で4本） |
| サブエージェント | プロジェクト `.claude/agents/` に3本（status-checker / script-fixer / analyst）。個人 `~/.claude/agents/` は無し |
| プラグイン（claude.ai アカウント） | 16本有効: Slack、small-business、product-management、marketing、legal、engineering、design、data、bio-research、ai-governance-legal、claude-md-management、claude-code-setup、feature-dev、skill-creator、tavily、productivity |
| ローカルのマーケットプレイス | claude-plugins-official のみ登録（ローカル `/plugin` でのインストールは0本） |
| MCP | ユーザー設定に notion のみ。プロジェクト `.mcp.json` 無し。プラグイン由来の MCP が約56件「要認証」のまま（未使用） |
| 設定 | `~/.claude/settings.json` に permissions・hooks 無し。プロジェクト `.claude/settings.json` 無し（`settings.local.json` は gitignore） |
| CLAUDE.md | 93行（200行以内） |

所見: 競艇と無関係のプラグイン（bio-research、legal、ai-governance-legal、small-business、marketing、product-management、design、slack、productivity）が説明文と要認証 MCP で常時コンテキストを使っている。絶対ルール（DB・アーカイブ・封印文書を変えない）はまだ CLAUDE.md の文章頼みで、強制する仕組みが無い。

## 2. 整備案（優先順）

### P1 permissions＋hooks で絶対ルールを強制（草案作成済み）
- `.claude/settings.json`: deny＝`archive/**`・`*.db`・`reports/seal_*.md`・`.env` の編集、`.env` の読取、強制 push。ask＝`git push origin master`、`git reset --hard`。
- `.claude/hooks/guard.py`（PreToolUse、標準ライブラリのみ）:
  - deny: DB 本体・archive・封印済み prereg（既存かつ DRAFT でないもの）・seal・.env の編集。`rm -rf`、強制 push、アーカイブ DB への mode=ro なしの書き込み。
  - ask: `ml/models/`・`ml/paper_*.py`・`run_paper*.py`・`run_daily.sh`・`collector/scheduler.py`・`prod/` の編集、master への push、`DELETE/DROP/UPDATE` を含むコマンド。
  - 11ケースで判定を確認済み（封印 prereg→deny、DRAFT→通過、suimen.db→deny、paper_win.py→ask、pc.html→通過、通常 push→通過、force→deny、master push→ask、archive DELETE→deny、rm -rf→deny、ls→通過）。
  - 注意: フックが落ちた場合は通す（fail-open）。Windows の `python`（標準ライブラリのみ）で動く。
- 影響: Claude の編集操作だけ。収集・paper・タスクスケジューラのプロセスには作用しない。

### P2 自作スキル4本を `.claude/skills/` に（草案作成済み、各20〜30行）
| スキル | 起動 | 内容 |
|---|---|---|
| collect-race-data | 手動 `/collect-race-data` のみ | 稼働確認（health_check、odds_ts の速い引き方）→ 欠落 K の取り直し・Open API 補完（明示時のみ）。scheduler の間隔は変えない |
| paper-record | 自動可 | 件数・欠測の確認、封印2件は判定まで回収率を計算しない、中間報告は回収率＋レース単位CI |
| backtest-verify | 自動可 | 期間分割、asof_racer、確定オッズ補正、学習期間で1つ選ぶ、CI下限>100%、報告項目、WSL メモリ注意 |
| site-check | 自動可 | /pc 基準、.bak、restart_api、/pc・/lab 200 確認、旧版の再エンコード手順 |
- アカウントの kyotei-research は backtest-verify と重複する。リポジトリ版を正本にし、kyotei-research は承認後に無効化を提案（クラウドスレッドにも載るのはリポジトリ版）。

### P3 プラグインは減らす方向（ユーザー操作、承認後）
- 無効化を推奨（9本）: bio-research、legal、ai-governance-legal、small-business、marketing、product-management、design、slack、productivity。claude.ai の Customize から外す。
- 残す: engineering、data、claude-md-management、claude-code-setup、feature-dev、skill-creator、tavily。
- 新規追加は不要。code-review は同梱の `/code-review` で足り、claude-md-management は導入済み。frontend-design（中身は SKILL.md 1本、hooks・MCP なし）は画面改修を増やす時だけ。security-guidance は SessionStart で Agent SDK を入れる hooks を含むので入れない。

### P4 MCP は増やさない
- Playwright MCP（公式は `npx @playwright/mcp@latest` で版固定なし）は入れない。画面確認はデスクトップの組み込みブラウザと site-check で足りる。
- DB 用 MCP も入れない。DB は既存どおりスクリプトから `mode=ro` で読む。

### P5 定期アップデートの仕組み（作成済み）
- `ops/claude/update_routine.md`: 週1（日曜15分）・月1（第1日曜、`/doctor`）・自動更新設定・戻し方・採用中一覧。
- `ops/claude/weekly_check.ps1`: 読取のみ。版・更新結果・チャンネル、アカウントスキル／公式プラグイン／プロジェクト設定の前回からの変化、回帰確認（/pc・/lab・health_check）を `ops/claude/update_log.md` に1件追記し、`snapshot.json` を更新。
- 初回記録済み（12/13 23:10、/pc 200・/lab 200・health 正常）。
- 任意: Windows タスク `SuimenClaudeWeekly`（日曜10:00 に weekly_check.ps1）を追加できる。手書き欄（/changelog 要点、差分確認）は Claude セッションで埋める。

### P6 CLAUDE.md
- 93行で上限内。追記は「Claude の道具（skills・hooks・更新手順）」の所在を示す1行だけ。

## 3. 承認していただきたいこと
1. P1（settings.json＋guard.py）・P2（スキル4本）・P5（ops/claude）・P6 を master に入れる。
2. P3 のプラグイン9本の無効化（claude.ai 側の操作。ご本人が行う）と kyotei-research の無効化。
3. 任意: Windows タスク `SuimenClaudeWeekly` の追加、`autoUpdatesChannel` を `stable` に切り替えるか（現状 latest）。

## ロールバック
- master 反映後は `git revert <commit>`。フックだけ止めるなら `.claude/settings.json` の `hooks` を削除。
