# 変更記録 2026-12-12 外部レビュー対応

- 依頼：saku（2026-12-12 07:23 JST、プロジェクトスレッドで指摘1〜7の対応を依頼）
- 実施：Claude（調査・検証役）。worktree ブランチ `claude/friendly-blackwell-7098ca` に入れた。main 側（本番で動くコード）には未反映。
- paper 記録中のルール・閾値・モデルは変えていない。

## 変更内容
| ファイル | 内容 | 本番への影響 |
|---|---|---|
| analysis/archive/win_wf.py | ドリフトの抽選プールを枠×確率帯に変更（旧挙動は引数 lane_win_bin で再現できる）。実測単勝ドリフトの wd シナリオを追加。CI をレース単位ブートストラップに変更。years_gt1 は検証年のみで数える | なし（検証用） |
| analysis/archive/win_wf_prep.py | WSL パス対応。suimen.db から実測単勝ドリフトを取り込む（読み取りのみ） | なし |
| ml/features.py | `asof_racer` 引数を追加（既定 False）。True のとき、期別成績の公開前のレースでは racer/course 系を NaN にする | 既定では出力が変わらない（一致を確認） |
| ml/paper_rule.py, ml/paper_rule_f.py | 学習時の特徴量列が欠けたら skip（理由つき）。今は欠落列0なので判断は変わらない | main に反映した時点から有効 |

## 本番（main）への反映（2026-12-12 08:17 JST saku 承認、同日反映）
- 承認内容: (1) 採用基準を「事前登録した1ルールのレース単位CI下限が100%超」に変更し、合成ドリフト由来の回収率を採用根拠にしないことを CLAUDE.md に明記。(2) paper_rule の欠落列 skip を、テストで確認したうえで本番に入れる。
- 反映前テスト（`analysis/review/test_paper_missing_col.py`、空の一時DBに本番DBを読み取り専用で ATTACH）:
  - T1 通常判断: 本番で記録済みの paper 3レース・paper_f 3レースを再判断。買い目・EV はすべて本番と一致。
  - T2 列欠落: build_features の出力から racer_win_rate を落とす。paper・paper_f とも status=skip、note「特徴量列欠落1: ['racer_win_rate']」、買い目0。
  - T3 突合: skip が混ざっても settle()/summary() は正常。T1 の的中・払戻は本番と一致（paper 3件、paper_f 5件）。
  - skip したレースは、列が戻っても再判断されない（従来どおり "already"）。
- 反映: main の ml/paper_rule.py, ml/paper_rule_f.py（worktree と同じ差分 +4行ずつ）、main と worktree の CLAUDE.md（採用基準2行の追加、12月目標の基準の書き換え）。
- 稼働中の run_paper.py --loop（12/12 08:0x 起動）は旧コードのまま。新コードは次回の起動（通常は翌日の run_daily.sh）から有効。

## ロールバック
- worktree：`git checkout 407f6a9 -- <file>`。または同じ場所の `<file>.bak_20261212review`（git 管理外）から戻す。
- main：`ml/paper_rule.py.bak_20261212review`、`ml/paper_rule_f.py.bak_20261212review`、`CLAUDE.md.bak_20261212review` を元の名前に戻す。
