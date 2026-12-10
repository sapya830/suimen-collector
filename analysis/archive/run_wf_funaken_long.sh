#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
for s in "$@"; do nice -n 10 ./.venv/bin/python3 -u analysis/archive/wf_funaken_long.py $s >> analysis/archive/wf_funaken_long.log 2>&1; done
