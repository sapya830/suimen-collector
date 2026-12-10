#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector
./.venv/bin/python3 analysis/archive/feat_funaken.py > analysis/archive/feat_funaken.log 2>&1 && ./.venv/bin/python3 analysis/archive/ablate_funaken.py > analysis/archive/ablate_funaken.log 2>&1
