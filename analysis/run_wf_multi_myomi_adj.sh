#!/bin/bash
# paper補正確率で複数点・合成オッズの妙味を検証（本番は変えない）。2026-12-10
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 -u analysis/wf_multi_myomi_adj.py > analysis/wf/multi_myomi_adj.log 2>&1
