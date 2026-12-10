#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 analysis/wf_eval.py > analysis/wf/eval.log 2>&1
