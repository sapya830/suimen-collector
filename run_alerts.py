#!/usr/bin/env python3
"""注目レースアラート常駐ランナー（Discord通知）。

締切が近いレースを走査し、3信号（妙味/大荒れ/本命高信頼×高オッズ）が発火した
レースだけ Discord に1回通知する（重複防止つき）。オッズ板は scheduler(start.py)が
締切前に集めている前提。モデルは ml/models に学習済みであること。

Webhook URL の渡し方（コードに書かない）:
  環境変数 DISCORD_WEBHOOK_URL、または --webhook 引数。

使い方:
  python run_alerts.py --test                       # Discordへテスト送信
  python run_alerts.py --race-id 12345 --dry-run     # 1レースの信号を表示(送らない)
  python run_alerts.py --loop --lead 30 --stage post # 締切30分前以内を巡回して通知
  python run_alerts.py --date 2026-07-18 --dry-run    # 指定日を一括評価(送らない)
"""
from __future__ import annotations

import argparse
import json
import os
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from collector.db import connect
from ml.alerts import compute_signals, build_discord_payload, send_discord, DISCLAIMER
from ml.x_poster import format_tweet, post_tweet
from ml.forecast import log_forecast, post_results


def _ingest_today_k(conn):
    """本日の競走成績(K)を取込む（結果突合用）。まだ無ければ静かにスキップ。"""
    from datetime import date as _d
    from collector.download import fetch_text
    from collector.ingest import ingest_k
    try:
        ingest_k(conn, _d.today().isoformat(), fetch_text("K", _d.today()))
    except Exception:
        pass

STATE = Path(__file__).resolve().parent / "alerts_state.json"


def _load_state() -> set:
    if STATE.exists():
        try:
            return set(json.loads(STATE.read_text()))
        except Exception:
            return set()
    return set()


def _save_state(s: set) -> None:
    STATE.write_text(json.dumps(sorted(s)), encoding="utf-8")


PAPER_STATE = Path(__file__).resolve().parent / "alerts_paper_state.json"


def _paper_notify(conn, webhook, dry_run=False) -> int:
    """paper ルール（3連単、60秒前オッズ<30 かつ 補正確率×オッズ>1.0）に当てはまったレースを通知。
    paper は締切58秒前〜締切に判断するので、通知は締切直前〜直後になる。購入なしの記録の知らせ。2026-12-11 案A"""
    try:
        sent = set(json.loads(PAPER_STATE.read_text())) if PAPER_STATE.exists() else set()
    except Exception:
        sent = set()
    try:
        rows = conn.execute("""SELECT b.race_id, group_concat(b.combo || ' ' || printf('%.1f', b.odds) || '倍', '、') bets, count(*) n
                               FROM paper_bets b JOIN race r ON r.id=b.race_id
                               WHERE r.race_date=? GROUP BY b.race_id""", (date.today().isoformat(),)).fetchall()
    except Exception as e:  # noqa: BLE001  paper テーブルが無い等。通知全体は止めない
        print("paper通知スキップ:", e); return 0
    n = 0
    for r in rows:
        rid = r["race_id"]
        if rid in sent:
            continue
        meta = _race_meta(conn, rid)
        res = {"signals": [{"type": "paper該当", "msg": f"paperルールに該当（{r['n']}点）: {r['bets']}"}]}
        if dry_run:
            print(f"[paper] {meta.get('venue')} {meta.get('rno')}R " + res["signals"][0]["msg"]); continue
        try:
            send_discord(webhook, build_discord_payload(meta, res)); sent.add(rid); n += 1
            print(f"通知: {meta.get('venue')} {meta.get('rno')}R paper該当")
        except Exception as e:  # noqa: BLE001
            print(f"Discord失敗 paper rid={rid}: {e}")
    if not dry_run:
        PAPER_STATE.write_text(json.dumps(sorted(sent)), encoding="utf-8")
    return n


def _race_meta(conn, race_id: int) -> dict:
    row = conn.execute(
        "SELECT r.race_no, r.close_at, v.name AS venue "
        "FROM race r JOIN venue v ON v.jcd=r.jcd WHERE r.id=?", (race_id,)).fetchone()
    if not row:
        return {}
    return {"rno": row["race_no"], "close_at": row["close_at"], "venue": row["venue"]}


def _upcoming(conn, lead_min: int, d: date) -> list[int]:
    """指定日の、締切が今から lead_min 分以内(かつ未締切)のレースID。"""
    now = datetime.now()
    rows = conn.execute(
        "SELECT id, close_at FROM race WHERE race_date=? AND close_at IS NOT NULL",
        (d.isoformat(),)).fetchall()
    out = []
    for r in rows:
        try:
            hh, mm = r["close_at"].split(":")
            close = datetime.combine(d, datetime.min.time()).replace(hour=int(hh), minute=int(mm))
        except Exception:
            continue
        if timedelta(minutes=-2) <= (close - now) <= timedelta(minutes=lead_min):
            out.append(r["id"])
    return out


def _scan(conn, race_ids, args, webhook, seen) -> int:
    sent = 0
    x_creds = getattr(args, "x_creds", None)
    for rid in race_ids:
        if rid in seen and not args.dry_run:
            continue
        res = compute_signals(conn, rid, args.stage, ev_min=args.ev_min,
                              ev_min_prob=args.ev_min_prob,
                              arashi_max_fav=args.arashi_fav)
        if not res or not res["signals"]:
            continue
        meta = _race_meta(conn, rid)
        tweet = format_tweet(meta, res)
        if args.dry_run:
            print(f"[{meta.get('venue')} {meta.get('rno')}R] "
                  + " / ".join(s["msg"] for s in res["signals"]))
            if x_creds is not None:
                print("  TWEET>> " + tweet.replace("\n", " / "))
            continue
        fired = False
        if webhook:                       # Discord
            try:
                send_discord(webhook, build_discord_payload(meta, res)); fired = True
            except Exception as e:  # noqa: BLE001
                print(f"Discord失敗 rid={rid}: {e}")
        if x_creds:                       # X(Twitter)
            r = post_tweet(x_creds, tweet)
            if r.get("error"):
                print("X投稿失敗:", r["error"])
            else:
                fired = True
                print(f"X投稿: {meta.get('venue')}{meta.get('rno')}R id={r.get('id')}")
        if fired:
            seen.add(rid); sent += 1
            print(f"通知: {meta.get('venue')} {meta.get('rno')}R "
                  + "/".join(s["type"] for s in res["signals"]))
    if not args.dry_run:
        _save_state(seen)
    return sent


def main() -> None:
    ap = argparse.ArgumentParser(description="注目レースアラート(Discord)")
    ap.add_argument("--webhook", default=os.environ.get("DISCORD_WEBHOOK_URL"))
    ap.add_argument("--test", action="store_true", help="Discordへテスト送信")
    ap.add_argument("--race-id", type=int, help="単一レースを評価")
    ap.add_argument("--date", help="指定日を一括評価(YYYY-MM-DD)")
    ap.add_argument("--loop", action="store_true", help="締切前レースを巡回")
    ap.add_argument("--lead", type=int, default=30, help="締切の何分前から対象か")
    ap.add_argument("--interval", type=int, default=60, help="巡回間隔(秒)")
    ap.add_argument("--stage", choices=["pre", "post"], default="pre")
    ap.add_argument("--ev-min", type=float, default=3.0, help="妙味EV下限(既定3.0)")
    ap.add_argument("--ev-min-prob", type=float, default=0.08,
                    help="妙味の対象にするモデル確率の下限(既定0.08。穴目ノイズ除去)")
    ap.add_argument("--arashi-fav", type=float, default=0.30, help="本命不在の閾値(既定0.30)")
    ap.add_argument("--x", action="store_true", help="X(Twitter)にも投稿する")
    ap.add_argument("--dry-run", action="store_true", help="送らずに表示")
    args = ap.parse_args()

    # 設定解決: --webhook > 環境変数 > alert_config.json(gitignore対象)
    cfg_data = {}
    cfg = Path(__file__).resolve().parent / "alert_config.json"
    if cfg.exists():
        try:
            cfg_data = json.loads(cfg.read_text(encoding="utf-8"))
        except Exception:
            cfg_data = {}
    if not args.webhook:
        args.webhook = cfg_data.get("discord_webhook")
    # X の資格情報（--x 指定時のみ有効化）。alert_config.json の "x" オブジェクト。
    args.x_creds = cfg_data.get("x") if args.x else None
    # 的中速報Webhook（結果確定後に的中を投稿）
    args.results_webhook = cfg_data.get("discord_results_webhook")

    if args.test:
        if not args.webhook:
            print("Webhook未設定: DISCORD_WEBHOOK_URL か --webhook を指定"); return
        r = send_discord(args.webhook, {"content": "✅ 水面読みアラート テスト送信\n" + DISCLAIMER})
        print("test send:", r); return

    conn = connect()
    seen = _load_state()

    if args.race_id:
        _scan(conn, [args.race_id], args, args.webhook, seen); return
    if args.date:
        rows = conn.execute("SELECT id FROM race WHERE race_date=?", (args.date,)).fetchall()
        _scan(conn, [r["id"] for r in rows], args, args.webhook, seen); return

    if args.loop:
        if not args.webhook and not args.dry_run:
            print("Webhook未設定: DISCORD_WEBHOOK_URL か --webhook を指定"); return
        print(f"アラート巡回開始（締切{args.lead}分前以内 / {args.interval}秒間隔）")
        _last_res = 0.0
        while True:
            try:
                ids = _upcoming(conn, args.lead, date.today())
                for _rid in ids:            # フォワード検証: 締切前の予想を記録
                    try:
                        log_forecast(conn, _rid, args.stage)
                    except Exception:
                        pass
                _scan(conn, ids, args, args.webhook, seen)
                # 結果処理(K取込→突合→的中速報)を10分ごとに
                if args.results_webhook and time.time() - _last_res > 600:
                    _ingest_today_k(conn)
                    n = post_results(conn, args.results_webhook)
                    if n:
                        print(f"的中速報 {n}件 投稿")
                    _last_res = time.time()
            except Exception as e:  # noqa: BLE001
                print("巡回エラー:", e)
            # paper該当は締切直前に決まるので、待ち時間中も20秒ごとに確認（2026-12-11 案A）
            waited = 0
            while waited < args.interval:
                time.sleep(min(20, args.interval - waited)); waited += 20
                if args.webhook:
                    try:
                        _paper_notify(conn, args.webhook)
                    except Exception as e:  # noqa: BLE001
                        print("paper通知エラー:", e)
    else:
        print("--test / --race-id / --date / --loop のいずれかを指定")


if __name__ == "__main__":
    main()
