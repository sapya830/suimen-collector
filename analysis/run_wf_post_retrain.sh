#!/bin/bash
# post モデル学び直し検証（本番モデルは触らない）。2026-12-10
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 -u analysis/wf_post_retrain.py > analysis/wf/post_retrain.log 2>&1
