#!/bin/bash
# Open API 日次補完（daily_fill.py）を切り離して実行。引数はそのまま渡す（例: --apply）
cd /mnt/c/Users/saqya/suimen-collector || exit 1
mkdir -p analysis/opendata/fill_logs
# 収集時間帯(7〜22時)に遅れて起動した場合は本番DBに書かない（--apply を外して確認のみ）
h=$(date +%-H); if [ "$h" -ge 7 ] && [ "$h" -lt 22 ]; then set -- "${@/--apply/}"; fi
echo "=== $(date) $* ===" >> analysis/opendata/fill_logs/run.log
timeout 1500 ./.venv/bin/python3 -u analysis/opendata/daily_fill.py "$@" >> analysis/opendata/fill_logs/run.log 2>&1
echo "=== exit $? $(date) ===" >> analysis/opendata/fill_logs/run.log
