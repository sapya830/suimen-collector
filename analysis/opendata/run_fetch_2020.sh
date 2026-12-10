#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 -u analysis/opendata/fetch_openapi.py 2020-01-01 2025-12-31 > analysis/opendata/fetch_2020.log 2>&1
