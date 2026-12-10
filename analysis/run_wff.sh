#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 analysis/archive/racer_stats.py > analysis/archive/racer_stats.log 2>&1 && ./.venv/bin/python3 analysis/wf_funaken.py > analysis/wf/step2_funaken.log 2>&1
