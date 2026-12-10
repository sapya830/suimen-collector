# 変更記録: alerts.log が空になる問題の修正

- 承認者: saku（プロジェクトスレッドで「OK」）
- 日時: 2026-12-10 04:27 JST 承認、同時刻に反映
- 対象: `run_daily.sh` 20行目
- 種別: ログ出力の修正のみ（モデル・ルール・閾値・購入ルールの変更なし）

## 原因
`run_alerts.py` は `print`（`flush` なし）で出力し、`>> alerts.log` へのリダイレクト時は Python の stdout が全バッファリング（約8KB）になる。
アラートは出力量が少なく8KBに届かないまま、収集終了時の `kill $AL`（SIGTERM）でバッファが破棄されていた。
`alerts_state.json` は 2026-12-09 21:54 まで更新されており、巡回自体は動いていた。`run_paper.py` は `flush=True` 付きのため paper.log は正常。

## 変更内容
```diff
-./.venv/bin/python3 run_alerts.py --loop --lead 30 --stage pre >> alerts.log 2>&1 &
+./.venv/bin/python3 -u run_alerts.py --loop --lead 30 --stage pre >> alerts.log 2>&1 &
```

## 確認
- `bash -n run_daily.sh`: OK
- 次回起動後、alerts.log に「アラート巡回開始（締切30分前以内 / 60秒間隔）」がすぐ出ることを確認する（未確認）。

## ロールバック
`cp -p run_daily.sh.bak_20261210alerts run_daily.sh`

## 追加変更（2026-12-10 04:31 JST、saku 承認）
再発防止のため、`CLAUDE.md`（実行環境）と `.claude/agents/script-fixer.md` に1行追記:
「ログにリダイレクトして裏で動かす Python は、`python3 -u` で起動するか `print(..., flush=True)` にする」
ロールバック: `CLAUDE.md.bak_20261210u` / `.claude/agents/script-fixer.md.bak_20261210u` から戻す。

## アラートの手動再起動（2026-12-10 09:10 JST、saku 承認「再起動して」）
- `-u` 反映後のログで、08:21 起動のアラートが hayami の dtype エラー（`巡回エラー: pandas dtypes must be int, float or bool.`）を48回出していると判明。同日 09:05 頃の `ml/features.py` hayami 修正が起動中のプロセスに反映されていなかったため。
- PID 516 のみ停止し、`setsid nohup timeout 51600 ./.venv/bin/python3 -u run_alerts.py --loop --lead 30 --stage pre >> alerts.log` で再起動（23:30 頃に自動停止。run_daily.sh の `kill $AL` は旧PIDを指すため）。収集・paper には触れていない。
- 再起動後はエラーなし、通知 2 件を確認。
