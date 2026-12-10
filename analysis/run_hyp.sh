#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 analysis/archive/hyp_long.py > analysis/archive/hyp_long.log 2>&1
