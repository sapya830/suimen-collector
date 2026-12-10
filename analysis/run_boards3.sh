#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
nice -n 10 ./.venv/bin/python3 -u analysis/wf_boards3.py > analysis/wf/boards3.log 2>&1
