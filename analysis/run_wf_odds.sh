#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
nice -n 10 ./.venv/bin/python3 -u analysis/wf_odds.py > analysis/wf/wf_odds.log 2>&1
