#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector
./.venv/bin/python3 analysis/archive/$1.py > analysis/archive/$1.log 2>&1
