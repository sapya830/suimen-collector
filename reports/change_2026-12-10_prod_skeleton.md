# 2026-12-10 本番固定コードの骨組み追加

- 依頼: saku（2026-12-10 「全部進めて」）
- 内容: `prod/` を新規作成（rules.py / ledger.py / engine.py / config/live_rules.json / test_prod.py / README.md）
- 設定は enabled:false・全ルール null。購入処理なし。run_daily.sh・run_paper.py・自動実行には接続していない。既存ファイルの変更は CLAUDE.md の構成欄に1行追記のみ。
- 検証: ダミーデータのユニットテスト8件すべて成功（EV閾値・オッズ上限・券種、1レース上限、1日上限、連敗停止と翌日リセット、的中で連敗リセット、全判断のログ、不正設定の無効化）。
- ロールバック: `prod/` を削除、CLAUDE.md を `CLAUDE.md.bak_20261210p` に戻す。
