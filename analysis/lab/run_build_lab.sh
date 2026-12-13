#!/bin/bash
# 分析ページ用 data/lab.db を作り直す（既存DBは読むだけ）
cd /mnt/c/Users/saqya/suimen-collector || exit 1
mkdir -p analysis/lab/logs
timeout 1500 ./.venv/bin/python3 -u analysis/lab/build_lab.py "$@" >> analysis/lab/logs/build.log 2>&1
echo "=== exit $? $(date) ===" >> analysis/lab/logs/build.log
