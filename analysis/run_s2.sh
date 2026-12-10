#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 analysis/wf_step2.py > analysis/wf/step2.log 2>&1
