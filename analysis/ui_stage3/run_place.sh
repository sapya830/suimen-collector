#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
W=/mnt/c/Users/saqya/suimen-collector/.claude/worktrees/confident-dubinsky-9b0049
./.venv/bin/python3 -u $W/analysis/ui_stage3/place_calib.py > $W/analysis/ui_stage3/place_calib.log 2>&1
