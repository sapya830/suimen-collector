---
name: paper-record
description: paper 記録（paper / paper_f / paper_win / TMQ-150 / COMBO-Q8、購入なしの前向き記録）の件数・回収率・CI を読み取り専用で集計し、中間報告を書く手順。ルールや閾値は変えない。
disable-model-invocation: true
---

# paper 記録の確認と報告（読み取りのみ）

## 守ること（最優先）
- ルール・閾値・モデル・対象の変更はしない。変更案はウォークフォワード結果を添えて承認を取り、`reports/change_YYYY-MM-DD_<内容>.md` を残す。
- 封印済み（TMQ-150: `reports/prereg_tmq150_2026-12-12.md`、COMBO-Q8: `reports/prereg_combo_q8_2026-12-13.md`）は**判定時まで回収率・的中率を計算しない**。途中は件数と欠測率のみ。封印文書は編集しない（hooks でも止まる）。
- 購入はしない。記録は各100円の仮想。
- `run_paper.py --summary` は突合（settle）で DB に書くので、このスキルでは使わない。突合は `run_paper.py --loop` が5分ごとに行っている。

## 集計（WSL、リポジトリ直下）
```
./.venv/bin/python3 -u .claude/skills/paper-record/paper_report.py [--since 2026-12-09] [--boot 2000]
```
- suimen.db を `mode=ro` で開く。worktree から実行しても本体の suimen.db を読む（`SUIMEN_DB` で上書き可）。
- 出力: paper / paper_f / paper_win（ルール別）の レース数・購入・払戻・回収率・レース単位ブートストラップ95%CI・的中レース・最大DD・未確定。TMQ-150 / COMBO-Q8 は件数のみ。
- COMBO-Q8 の欠測率は `./.venv/bin/python3 -u run_paper_combo_q8.py --summary`（反映後。件数・欠測率のみ出る設計）。
- ログは末尾20行だけ: `tail -20 paper.log`

## 中間報告の形（paper / paper_f / paper_win のみ）
- 件数ではなく回収率とレース単位CIで出す（採用基準は事前登録1ルールの検証期間CI下限 > 100%）。
- 的中率・件数・最大ドローダウン・オッズ逆算確率との比較を添える。
- 正常時は1行。異常（記録漏れ、判断時刻のずれ、未確定の滞留、欠測率の急増）だけ詳しく。
