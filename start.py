#!/usr/bin/env python3
"""水面読みコレクター 一発起動（クロスプラットフォーム版）。

  python start.py                当日ぶんを取込み、API＋締切連動収集を起動
  python start.py 2026-07-05     日付指定
  PORT=9000 python start.py      ポート変更(既定8000)
  NO_SCHEDULER=1 python start.py API配信のみ
  SKIP_INGEST=1 python start.py  取込を飛ばして即起動

Ctrl+C で API・スケジューラをまとめて停止します。
依存が未導入なら先に:  pip install -r requirements.txt
"""
from __future__ import annotations

import datetime
import os
import sqlite3
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable


def racer_loaded() -> bool:
    try:
        c = sqlite3.connect(os.environ.get("SUIMEN_DB", os.path.join(ROOT, "suimen.db")))
        has = c.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='racer'"
        ).fetchone()[0]
        return bool(has) and c.execute("SELECT count(*) FROM racer").fetchone()[0] > 0
    except Exception:
        return False


def main() -> None:
    os.chdir(ROOT)
    date = sys.argv[1] if len(sys.argv) > 1 else datetime.date.today().isoformat()
    port = os.environ.get("PORT", "8000")
    print(f"==== 水面読みコレクター 起動 ({date}) ====")

    if os.environ.get("SKIP_INGEST") != "1":
        if not racer_loaded():
            print("[fan] 選手マスタ(期別成績)を取込...")
            subprocess.run([PY, "run_fan.py"])
        else:
            print("[fan] 選手マスタは取込済み。スキップ。")
        print(f"[batch] {date} の番組表(B)を取込...")
        subprocess.run([PY, "run_batch.py", date, "B"])
        print(f"[batch] {date} の競走成績(K)を取込...")
        subprocess.run([PY, "run_batch.py", date, "K"])

    # 2026-12-13: 0.0.0.0 → 127.0.0.1（レビュー対応。外からは Tailscale serve 経由）
    api_cmd = [PY, "-m", "uvicorn", "api.server:app", "--host", os.environ.get("SUIMEN_API_HOST", "127.0.0.1"), "--port", port]
    api = None
    if os.environ.get("NO_API") == "1":
        # 2026-12-10: 表示用サーバーは run_api.sh が24時間動かす（SuimenApi）。ここでは起動しない
        print("[api] NO_API=1: API は run_api.sh 側で動かす（起動しない）")
    else:
        print(f"[api] http://localhost:{port}")
        api = subprocess.Popen(api_cmd)
    sched = None
    if os.environ.get("NO_SCHEDULER") != "1":
        print(f"[scheduler] {date} の締切連動収集を開始（オッズ時系列＋直前情報）")
        sched = subprocess.Popen([PY, "-m", "collector.scheduler", date])

    print("-" * 50)
    print("起動完了。水面読みの連携カードに上記URLを入れてください。")
    print("Ctrl+C で全プロセスを停止します。")
    print("API だけ再起動するには: pkill -f 'uvicorn api.server:app'（数秒で自動再起動、収集は止まらない）")
    print("-" * 50)

    # 2026-12-10: API が落ちても（または画面更新のため止めても）収集は止めず、API だけ自動で起動し直す。
    # 全体を畳むのはスケジューラ終了時（NO_SCHEDULER=1 のときは Ctrl+C のみ）。
    restarts = 0
    try:
        while True:
            time.sleep(1)
            if sched is not None and sched.poll() is not None:
                break
            if api is not None and api.poll() is not None:
                restarts += 1
                if restarts > 50:
                    print("[api] 再起動が多すぎるため API の自動再起動を止めます", flush=True)
                    if sched is None:
                        break
                    continue
                print(f"[api] 終了を検知（code={api.returncode}）。再起動します（{restarts}回目）", flush=True)
                time.sleep(2)
                api = subprocess.Popen(api_cmd)
    except KeyboardInterrupt:
        pass
    finally:
        print("\n停止中...")
        procs = [p for p in (api, sched) if p is not None]
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            try:
                p.wait(timeout=5)
            except Exception:
                p.kill()
        print("停止しました。")

if __name__ == "__main__":
    main()
