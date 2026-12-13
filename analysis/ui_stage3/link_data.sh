#!/bin/bash
W=/mnt/c/Users/saqya/suimen-collector/.claude/worktrees/confident-dubinsky-9b0049
M=/mnt/c/Users/saqya/suimen-collector
mkdir -p $W/data
for f in lab.db manshu.db series_cache.json; do [ -e $W/data/$f ] || ln -s $M/data/$f $W/data/$f; done
ls -la $W/data
