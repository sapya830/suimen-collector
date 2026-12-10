#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 analysis/train_paper_f.py > analysis/wf/train_paper_f.log 2>&1
