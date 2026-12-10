#!/bin/bash
# pre モデル学び直し検証（本番モデルは触らない）。2026-12-10
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 -u analysis/wf_retrain.py pre > analysis/wf/pre_retrain.log 2>&1
