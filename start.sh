#!/usr/bin/env bash
# 水面読みコレクター 一発起動
#   ./start.sh                当日ぶんを取り込み、API＋締切連動収集を起動
#   ./start.sh 2026-07-05     日付指定
#   PORT=9000 ./start.sh      ポート変更(既定8000)
#   NO_SCHEDULER=1 ./start.sh API配信のみ(収集ループなし)
#   SKIP_INGEST=1 ./start.sh  取り込みを飛ばして即起動
# Ctrl+C で API・スケジューラをまとめて停止します。
set -uo pipefail
cd "$(dirname "$0")"

DATE="${1:-$(date +%F)}"
PORT="${PORT:-8000}"

echo "==== 水面読みコレクター 起動 ($DATE) ===="

# --- 1. 依存チェック ---
if ! command -v lha >/dev/null 2>&1; then
  echo "✗ LZH解凍コマンド 'lha' がありません。次を実行してください:"
  echo "    sudo apt-get install -y lhasa"
  exit 1
fi

# --- 2. venv 準備（無ければ作成して依存導入） ---
if [ ! -d .venv ]; then
  echo "[setup] 仮想環境を作成し依存を導入します..."
  python3 -m venv .venv || { echo "✗ venv作成失敗。'sudo apt install -y python3-venv python3-full' を試してください"; exit 1; }
  ./.venv/bin/pip install -q --upgrade pip
  ./.venv/bin/pip install -q -r requirements.txt
fi
PY=./.venv/bin/python

# --- 3. データ取り込み ---
if [ "${SKIP_INGEST:-}" != "1" ]; then
  # 選手マスタ(ファン手帳)は未取込のときだけ
  need_fan=$($PY - <<'PYEOF'
import os, sqlite3
p = os.environ.get("SUIMEN_DB", "suimen.db")
try:
    c = sqlite3.connect(p)
    has = c.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name='racer'").fetchone()[0]
    n = c.execute("SELECT count(*) FROM racer").fetchone()[0] if has else 0
except Exception:
    n = 0
print(0 if n > 0 else 1)
PYEOF
)
  if [ "$need_fan" = "1" ]; then
    echo "[fan] 選手マスタ(期別成績)を取込..."
    $PY run_fan.py || echo "  (取込スキップ: 通信不可などの可能性)"
  else
    echo "[fan] 選手マスタは取込済み。スキップ。"
  fi

  echo "[batch] $DATE の番組表(B)を取込..."
  $PY run_batch.py "$DATE" B || echo "  (Bスキップ: 未公開の可能性)"
  echo "[batch] $DATE の競走成績(K)を取込..."
  $PY run_batch.py "$DATE" K || echo "  (Kスキップ: レース未終了なら正常)"
fi

# --- 4. API とスケジューラを同時起動、Ctrl+Cで一括停止 ---
pids=()
cleanup() {
  echo
  echo "停止中..."
  for p in "${pids[@]:-}"; do kill "$p" 2>/dev/null || true; done
  wait 2>/dev/null || true
  echo "停止しました。"
  exit 0
}
trap cleanup INT TERM

echo "[api] http://localhost:$PORT （LAN内は http://$(hostname -I 2>/dev/null | awk '{print $1}'):$PORT）"
$PY -m uvicorn api.server:app --host "${SUIMEN_API_HOST:-127.0.0.1}" --port "$PORT" &
pids+=($!)

if [ "${NO_SCHEDULER:-}" != "1" ]; then
  echo "[scheduler] $DATE の締切連動収集を開始（オッズ時系列＋直前情報）"
  $PY -m collector.scheduler "$DATE" &
  pids+=($!)
fi

echo "--------------------------------------------------"
echo "起動完了。水面読みの連携カードに上記URLを入れてください。"
echo "Ctrl+C で全プロセスを停止します。"
echo "--------------------------------------------------"
wait
