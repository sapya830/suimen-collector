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

## 本番（main）への反映（要承認）
- paper_rule / paper_rule_f の欠落列 skip は、run_paper.py --loop が読み込むコードの変更になる。承認後、main の該当2ファイルに同じ差分を当て、次回の起動から有効にする。

## ロールバック
- worktree：`git checkout 407f6a9 -- <file>`。または同じ場所の `<file>.bak_20261212review`（git 管理外）から戻す。
- main に反映した後は、反映前に作る `<file>.bak_20261212review` から戻す。
