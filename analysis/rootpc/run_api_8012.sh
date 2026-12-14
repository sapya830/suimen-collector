#!/bin/bash
# サイト整理の確認用：作業ツリーの API を 127.0.0.1:8012 で起動（本番DBを読むだけ。本番APIの8000には触れない）
W=/mnt/c/Users/saqya/suimen-collector/.claude/worktrees/objective-hugle-5bcf72
M=/mnt/c/Users/saqya/suimen-collector
cd $W || exit 1
for f in suimen.db data/lab.db data/manshu.db; do [ -e $W/$f ] || ln -s $M/$f $W/$f; done
exec $M/.venv/bin/python3 -u -m uvicorn api.server:app --host 127.0.0.1 --port 8012 > /tmp/api_8012.log 2>&1
