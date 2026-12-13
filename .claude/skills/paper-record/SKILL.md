---
name: paper-record
description: paper 記録（paper / paper_f / paper_win / TMQ-150 / COMBO-Q8、購入なしの前向き記録）の件数・欠測の確認と、中間報告の書き方。paper の状況確認や報告を頼まれたときに使う。ルールや閾値は変えない。
---

# paper 記録の確認と報告

## 守ること（最優先）
- ルール・閾値・モデル・対象の変更はしない。変更案はウォークフォワード結果を添えて承認を取り、`reports/change_YYYY-MM-DD_<内容>.md` を残す。
- 封印済み（TMQ-150: `reports/prereg_tmq150_2026-12-12.md`、COMBO-Q8: `reports/prereg_combo_q8_2026-12-13.md`）は**判定時まで回収率・的中率を計算しない**。途中集計は件数と欠測率のみ。封印文書は編集しない。
- 購入はしない。記録は各100円の仮想。

## 確認コマンド（WSL）
- COMBO-Q8: `./.venv/bin/python3 -u run_paper_combo_q8.py --summary [--date D]`（件数・欠測率のみ出る）
- paper 系: `./.venv/bin/python3 -u run_paper.py --summary`（突合 settle を伴う。封印2件の回収率はここで見ない）
- ログ末尾: `tail -20 paper.log`、`tail -20 paper_combo_q8.log`

## 中間報告の形（paper / paper_f / paper_win のみ）
- 件数ではなく回収率とレース単位ブートストラップ95%CIで出す（採用基準は CI 下限 > 100%）。
- 的中率・件数・最大ドローダウン・オッズ逆算確率との比較を添える。
- 正常時は1行。異常（記録漏れ、判断時刻のずれ、欠測率の急増）だけ詳しく。
