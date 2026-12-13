#!/bin/bash
# 表示用サーバー(API, port 8000)を24時間動かす。落ちたら数秒で起動し直す（収集とは別プロセス）。
# 起動は Task Scheduler "SuimenApi" → suimen_api.ps1（ログオン時＋10分ごとに死活確認）。2026-12-10 追加
cd /mnt/c/Users/saqya/suimen-collector || exit 1
echo "=== api loop start: $(date) ===" >> api.log
n=0
while true; do
  if ! (exec 3<>/dev/tcp/127.0.0.1/8000) 2>/dev/null; then
    # 2026-12-13: 0.0.0.0 → 127.0.0.1（外からは Windows 側の localhost 転送と Tailscale serve 経由だけにする）
    ./.venv/bin/python3 -m uvicorn api.server:app --host "${SUIMEN_API_HOST:-127.0.0.1}" --port 8000 >> api.log 2>&1
    echo "=== api exited code=$? $(date) ===" >> api.log
    n=$((n+1))
  fi
  # 短時間に何度も落ちる場合は間隔を空ける
  if [ $n -gt 20 ]; then sleep 300; n=0; else sleep 3; fi
done
