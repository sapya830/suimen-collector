#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 analysis/test_paper.py > analysis/wf/test_paper.log 2>&1
