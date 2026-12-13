#!/bin/bash
# 注目通知の3信号の実績再現（本番は変えない）。2026-12-10
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 -u analysis/wf_alert_signals.py > analysis/wf/alert_signals.log 2>&1
