#!/bin/bash
# API(画面)だけを起動（収集なし）。Tailscale経由の表示確認用。
cd /mnt/c/Users/saqya/suimen-collector || exit 1
./.venv/bin/python3 -m uvicorn api.server:app --host 127.0.0.1 --port 8000 > analysis/wf/api_only.log 2>&1
