#!/bin/bash
# API(uvicorn)だけを再起動する。start.py(2026-12-10以降)が数秒で自動起動し直す。収集は止まらない。
pkill -f 'uvicorn api.server:app --host 0.0.0.0' && echo "API を停止しました。start.py が自動で起動し直します。" || echo "API プロセスが見つかりません"
