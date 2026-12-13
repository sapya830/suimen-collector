#!/bin/bash
# 複数点・合成オッズの妙味検証（本番は変えない）。2026-12-10
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 -u analysis/wf_multi_myomi.py > analysis/wf/multi_myomi.log 2>&1
