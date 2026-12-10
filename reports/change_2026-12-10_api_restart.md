# 変更記録: API だけ再起動できるようにする（2026-12-10）

- 依頼: saku（改善案4「APIを収集と切り離す」を進める指示、2026-12-10 11:29 JST）
- 実施: Claude
- 変更 `start.py`（バックアップ `start.py.bak_20261210api`）:
  - 以前: API とスケジューラのどちらかが終わると全体を停止 → 画面を更新したくても API だけ再起動できなかった
  - 以後: API が終了しても収集は続け、2秒後に API を自動で起動し直す（上限50回）。全体の停止はスケジューラ終了時（NO_SCHEDULER=1 のときは Ctrl+C）
- 追加 `analysis/restart_api.sh`: `pkill -f 'uvicorn api.server:app --host 0.0.0.0'` で API を止める → start.py が自動再起動
- 検証: PORT=8002 NO_SCHEDULER=1 で起動 → API を kill → 約3秒後に 200 応答に復帰、Ctrl+C で全停止を確認
- 反映: 次回の start.py 起動から（今日動いている start.py は旧版のまま）
- ロールバック: `start.py.bak_20261210api` を戻す
