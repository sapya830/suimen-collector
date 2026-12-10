#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 analysis/qc.py > analysis/wf/qc.log 2>&1
