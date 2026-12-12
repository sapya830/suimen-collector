#!/bin/bash
# CLV検証のデータ準備（読み取りのみ）。main のディレクトリで実行。
cd /mnt/c/Users/saqya/suimen-collector
mkdir -p analysis/wf/clv
exec >> analysis/wf/clv/run.log 2>&1
echo "== start $(date)"
./.venv/bin/python3 -u /mnt/c/Users/saqya/suimen-collector/.claude/worktrees/angry-franklin-6c71fe/analysis/clv/clv_preds.py
for m in 2026-07 2026-08 2026-09 2026-10 2026-11 2026-12; do ./.venv/bin/python3 -u /mnt/c/Users/saqya/suimen-collector/.claude/worktrees/angry-franklin-6c71fe/analysis/clv/clv_boards.py $m; done
echo "== end $(date)"
