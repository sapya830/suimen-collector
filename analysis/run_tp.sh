#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 analysis/train_paper.py > analysis/wf/train_paper.log 2>&1
