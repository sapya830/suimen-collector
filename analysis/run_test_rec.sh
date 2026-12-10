#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 analysis/test_record.py > analysis/wf/test_record.log 2>&1
