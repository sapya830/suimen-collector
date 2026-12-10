#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 analysis/wf_combo.py > analysis/wf/combo.log 2>&1
