# CLAUDE.md・agents 更新（2026-12-12）

- 承認: saku（2026-12-12 09:55 JST、プロジェクトスレッド。点検レポート修正案1・2の反映を指示）
- 実施: Claude（調査・検証役）。main 作業ツリーに反映、未コミット。
- 点検報告: プロジェクトライブラリ `claude_md_audit_2026-12-12.md`
- モデル・購入ルール・閾値・コードは変更なし。TMQ-150 の記述には触れていない。status-checker.md は変更なし。

## 変更内容
| ファイル | 内容 |
|---|---|
| CLAUDE.md | パス修正3件（`analysis/opendata/run_daily_fill.sh`、archive_audit はライブラリ側、`model_pre.txt`/`model_post.txt`）。nohup の重複行を統合。paper_funaken.py/paper_features.py を特徴量に分類、index.html を旧SPAと明記。期別成績リーク（asof_racer=True）の注意を追加。12/12 撤回・不合格の結論を追加。paper 判定を回収率とレース単位CIに統一 |
| .claude/agents/analyst.md | 採用基準（事前登録1ルール・CI下限>100%）、合成ドリフト由来の回収率を根拠にしない、asof_racer=True を追加 |
| .claude/agents/script-fixer.md | `ml/paper_*.py` の判断ロジックは購入ルール扱いを追加 |

## 数値の確認
- step2 の CI は出典 `reports/review_response_2026-12-12.md` の記載「CI下限は82%」に合わせて書いた。指示にあった「77.7–142.5%」は出典に該当せず（77.7% と 142% は鮮度別表の別の列・別の行の値）、使っていない。

## ロールバック
- `CLAUDE.md.bak_20261212md`、`.claude/agents/analyst.md.bak_20261212md`、`.claude/agents/script-fixer.md.bak_20261212md` を元の名前に戻す。
