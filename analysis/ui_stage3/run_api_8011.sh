#!/bin/bash
# UI第3段階の確認用：作業ツリーの API を 127.0.0.1:8011 で起動（本番DBを読む。本番APIの8000には触れない）
W=/mnt/c/Users/saqya/suimen-collector/.claude/worktrees/confident-dubinsky-9b0049
M=/mnt/c/Users/saqya/suimen-collector
cd $W || exit 1
for f in suimen.db data/lab.db data/manshu.db; do [ -e $W/$f ] || ln -s $M/$f $W/$f; done
exec $M/.venv/bin/python3 -u -m uvicorn api.server:app --host 127.0.0.1 --port 8011 > $W/analysis/ui_stage3/api_8011.log 2>&1
