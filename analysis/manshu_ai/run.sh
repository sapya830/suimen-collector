#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 -u analysis/manshu_ai/$1.py $2 > analysis/manshu_ai/$1$2.log 2>&1
