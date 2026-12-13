#!/bin/bash
# Open API 日次補完（daily_fill.py）を切り離して実行。引数はそのまま渡す（例: --apply）
cd /mnt/c/Users/saqya/suimen-collector || exit 1
mkdir -p analysis/opendata/fill_logs
# 収集時間帯(7〜22時)に遅れて起動した場合は本番DBに書かない（--apply を外して確認のみ）
h=$(date +%-H); if [ "$h" -ge 7 ] && [ "$h" -lt 22 ]; then set -- "${@/--apply/}"; fi
echo "=== $(date) $* ===" >> analysis/opendata/fill_logs/run.log
timeout 1500 ./.venv/bin/python3 -u analysis/opendata/daily_fill.py "$@" >> analysis/opendata/fill_logs/run.log 2>&1
echo "=== exit $? $(date) ===" >> analysis/opendata/fill_logs/run.log
# 2026-12-10 万舟率の派生DB(data/manshu.db)を作り直す。既存DBは読むだけ
echo "=== manshu $(date) ===" >> analysis/opendata/fill_logs/run.log
timeout 900 ./.venv/bin/python3 -u analysis/manshu/build_manshu.py >> analysis/opendata/fill_logs/run.log 2>&1
echo "=== manshu exit $? $(date) ===" >> analysis/opendata/fill_logs/run.log
# 2026-12-10 分析ページ用の派生DB(data/lab.db)を作り直す（manshu.db のグレード等を使うので後に置く）。既存DBは読むだけ
echo "=== lab $(date) ===" >> analysis/opendata/fill_logs/run.log
timeout 1500 ./.venv/bin/python3 -u analysis/lab/build_lab.py >> analysis/opendata/fill_logs/run.log 2>&1
echo "=== lab exit $? $(date) ===" >> analysis/opendata/fill_logs/run.log
