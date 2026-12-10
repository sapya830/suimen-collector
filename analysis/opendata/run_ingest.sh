#!/bin/bash
cd /mnt/c/Users/saqya/suimen-collector || exit 1
for y in "$@"; do echo "== $y $(date)"; nice -n 10 ./.venv/bin/python3 -u analysis/opendata/ingest_openapi.py "${y}*.json.gz"; done >> analysis/opendata/ingest_2020.log 2>&1
