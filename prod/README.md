# prod/ 本番用固定コード（骨組み）

購入処理は持たない。出力は「シグナル」とログのみ。run_daily.sh・paper記録・自動実行には未接続。

- `config/live_rules.json` 採用ルール。現在は `enabled:false`・全項目 null（採用済みルール無し）。
  有効化には enabled=true、approved_by / approved_at / change_report、model.name、rule の全項目が必要。1つでも欠ければ自動で無効。
- `rules.py` 設定読込と判定。順番: 無効 → 連敗停止 → 1日上限 → 券種・オッズ上限・EV閾値で絞り込み → EV順に1レース上限 → 1日上限の残り枠。
- `ledger.py` 判断ログ `prod/live.db`（suimen.dbとは別）。全判断（disabled/error含む）を1レース1行で記録。設定ハッシュ・モデル名・判断前の状態も残す。当日使用額・連敗数はログから算出。連敗・上限は日ごとにリセット。
- `engine.py` 1レース分の実行。モデルは `MODEL_REGISTRY[model.name] = candidates_fn` で差し込む（未登録なら disabled）。
- テスト: `python3 -m unittest prod.test_prod -v`（ダミーデータ、一時DB）

ルールの採用・変更は CLAUDE.md の承認手順に従う（reports/change_*.md）。
