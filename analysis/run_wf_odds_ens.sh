#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
nice -n 10 ./.venv/bin/python3 -u analysis/wf_odds_ens.py > analysis/wf/wf_odds_ens.log 2>&1
