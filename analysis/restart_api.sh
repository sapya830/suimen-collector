#!/bin/bash
# API(uvicorn)だけを再起動する。run_api.sh(24時間ループ)が数秒で起動し直す。収集は止まらない。
pkill -f 'uvicorn api.server:app --host 0.0.0.0' && echo "API を停止しました。run_api.sh が数秒で起動し直します。" || echo "API プロセスが見つかりません"
