#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
nice -n 10 ./.venv/bin/python3 analysis/opendata/wf_seeds.py > analysis/opendata/wf_seeds.log 2>&1
