#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 analysis/wf_boards2.py > analysis/wf/boards2.log 2>&1
