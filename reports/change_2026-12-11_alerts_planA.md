# 注目通知を案Aに変更（2026-12-11 0時30分、承認: saku「おすすめ」＝案A）

## 内容
- ml/alerts.py: 「妙味/乖離」「本命妙味」を既定で止めた（compute_signals(myomi=False)）。根拠: 過去2か月の1点買いで回収率65%前後（reports/wf_alert_signals_2026-12-10.md）。「大荒れ予感」はそのまま。
- run_alerts.py: paperルール（3連単、60秒前オッズ<30 かつ 補正確率×オッズ>1.0）に該当したレースを Discord に通知（_paper_notify、状態 alerts_paper_state.json）。paper は締切58秒前〜締切に判断するため、通知は締切直前〜直後。巡回の待ち時間中も20秒ごとに確認。
- paper の判断・記録自体は変更なし。購入なし。
- 確認: 12/10 分で dry-run → 唐津9R「1-3-2 11.8倍」等、該当レースが文面どおり出る。本番反映は次回 run_daily.sh 起動時。
- バックアップ: ml/alerts.py.bak_20261211planA, run_alerts.py.bak_20261211planA
## ロールバック
- 上記2ファイルを .bak に戻す（alerts_paper_state.json は消してよい）。
