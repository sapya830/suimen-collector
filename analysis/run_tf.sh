#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 analysis/time_fetch.py > analysis/wf/time_fetch.log 2>&1
