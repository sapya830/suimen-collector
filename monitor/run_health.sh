#!/bin/bash
# 見張り実行ラッパ（Task Scheduler から wsl 経由で呼ぶ）。引数はそのまま health_check.py へ。
cd /mnt/c/Users/saqya/suimen-collector || exit 1
timeout 120 ./.venv/bin/python3 -u monitor/health_check.py "$@" >> monitor/health_run.log 2>&1
