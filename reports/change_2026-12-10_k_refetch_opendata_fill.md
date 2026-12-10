# 変更記録 2026-12-10：K取り直しの追加と Open API による本番DB補完

- 承認者：saku（プロジェクトスレッドで「その通りに進めて」「修正を進めて」、2026-12-10 02:46 / 03:14 JST）
- 実施：Claude

## 変更1：本番 suimen.db へ欠け分のみ追加（2026-12-10 02:56 JST）
- 内容：Open API（analysis/opendata/opendata.db）から、本番に無いレースだけ result / payout(3t,3f,2t,2f) / race_condition を3,045レース、before_info / before_entry を30,292レース追加。既存行の上書きなし。before_info.fetched_at='openapi' で識別可能。
- スクリプト：analysis/opendata/fill_production.py --apply
- ロールバック：analysis/opendata/filled_20261210_0256.json の result_race_ids について result/payout/race_condition を、before_race_ids について before_info/before_entry を DELETE。ただし K 取り直しで同じレースが公式Kに上書きされた後は、result 等は公式データなので削除不要。

## 変更2：run_daily.sh に前日〜3日前の K 取り直しを追加
- 内容：起動時に run_batch.py <日付> K を3日分（各 timeout 120秒、間隔5秒）。原因はナイター場のKが当日巡回終了後に公開され、取り込まれないこと。
- 確認：12/9 分が 84→120レース。
- バックアップ：run_daily.sh.bak_20261210_kfix
- ロールバック：cp run_daily.sh.bak_20261210_kfix run_daily.sh

## 影響
購入ルール・paper のコード・モデルは変更なし。検証レポート：analysis/opendata/opendata_2026-12-10.md
