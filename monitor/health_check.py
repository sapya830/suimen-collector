#!/usr/bin/env python3
"""自動実行の見張り（読み取りのみ。DBは mode=ro で開き、書き込みはしない）

確認項目:
  1. 収集   : start.py プロセス / odds_ts の最終取得時刻
  2. アラート: run_alerts プロセス（重複も検出）/ alerts_state.json 更新 / 今日の「アラート巡回開始」
  3. paper  : run_paper プロセス / 今日の paper_*_decisions 件数と最終時刻
  4. 画面   : http://127.0.0.1:8000/ （=/pc）と /m/board の応答（2026-12-14 /m 廃止に伴い / に変更）

使い方（WSL内）:
  ./.venv/bin/python3 -u monitor/health_check.py            # 結果を表示するだけ
  ./.venv/bin/python3 -u monitor/health_check.py --notify   # NGがあり、前回と状態が変わったらDiscordへ通知
出力: monitor/health.log（1行/回）, monitor/health_last.json（前回状態。通知の重複防止用）
"""
import argparse, json, os, sqlite3, subprocess, sys, urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JST = timezone(timedelta(hours=9))
STALE_MIN = 20          # 開催中にこれ以上更新が無ければNG


def now():
    return datetime.now(JST)


def procs(pattern):
    try:
        out = subprocess.run(["pgrep", "-af", pattern], capture_output=True, text=True).stdout
    except Exception:
        return []
    return [l for l in out.splitlines() if "pgrep" not in l and "timeout " not in l]


def parse_ts(s, day=None):
    """'HH:MM'（race.close_at, JST）または ISO（UTC付き）を JST の datetime にする"""
    if not s:
        return None
    s = str(s).strip()
    try:
        if len(s) <= 5 and ":" in s and day:
            h, m = s.split(":")
            return datetime.strptime(day, "%Y-%m-%d").replace(hour=int(h), minute=int(m), tzinfo=JST)
        d = datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=JST)
        return d.astimezone(JST)
    except Exception:
        return None


def http_ok(path):
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                "http://127.0.0.1:8000" + path, timeout=10) as r:
            return r.status, r.read(400)
    except Exception as e:
        return None, str(e).encode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--notify", action="store_true")
    a = ap.parse_args()

    t = now()
    today = t.strftime("%Y-%m-%d")
    res = []   # (項目, OK/NG/SKIP, 詳細)

    con = sqlite3.connect(f"file:{ROOT}/suimen.db?mode=ro", uri=True, timeout=30)
    rows = con.execute("SELECT id, close_at FROM race WHERE race_date=?", (today,)).fetchall()
    closes = sorted(c for c in (parse_ts(r[1], today) for r in rows) if c)
    if not closes:
        res.append(("開催", "SKIP", "今日のレースなし（または番組未取込）"))
        in_session = started = False
    else:
        first, last = closes[0], closes[-1]
        in_session = first - timedelta(minutes=60) <= t <= last + timedelta(minutes=10)
        started = t >= first
        res.append(("開催", "OK", f"{len(closes)}R 締切 {first:%H:%M}〜{last:%H:%M}"))

    # 1. 収集
    p = procs("start.py")
    ts = (con.execute("SELECT fetched_at FROM odds_ts ORDER BY id DESC LIMIT 1").fetchone() or [None])[0]
    lt = parse_ts(ts)
    if in_session:
        ok = bool(p) and lt and t - lt <= timedelta(minutes=STALE_MIN)
        res.append(("収集", "OK" if ok else "NG", f"proc={len(p)} 最終オッズ={lt:%H:%M}" if lt else f"proc={len(p)} 最終オッズ無し"))
    else:
        res.append(("収集", "SKIP", f"開催時間外 proc={len(p)} 最終オッズ={ts}"))

    # 2. アラート
    p = procs("run_alerts.py")
    st = os.path.join(ROOT, "alerts_state.json")
    smt = datetime.fromtimestamp(os.path.getmtime(st), JST) if os.path.exists(st) else None
    if in_session:
        ok = len(p) == 1 and smt and t - smt <= timedelta(minutes=STALE_MIN)
        note = f"proc={len(p)}" + ("（重複起動）" if len(p) > 1 else "") + (f" state更新={smt:%H:%M}" if smt else " state無し")
        res.append(("アラート", "OK" if ok else "NG", note))
    else:
        res.append(("アラート", "SKIP", f"開催時間外 proc={len(p)}"))

    # 3. paper
    p = procs("run_paper.py")
    n, lastd = 0, None
    day0 = t.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).isoformat()
    for tbl in ("paper_decisions", "paper_win_decisions", "paper_f_decisions"):
        c, m = con.execute(f"SELECT COUNT(*), MAX(decided_at) FROM {tbl} WHERE decided_at >= ?",
                           (day0,)).fetchone()
        n += c or 0
        md = parse_ts(m)
        if md and (lastd is None or md > lastd):
            lastd = md
    if in_session and started:
        ok = bool(p) and n > 0 and lastd and t - lastd <= timedelta(minutes=STALE_MIN + 10)
        res.append(("paper", "OK" if ok else "NG", f"proc={len(p)} 今日{n}件 最終={lastd:%H:%M}" if lastd else f"proc={len(p)} 今日0件"))
    elif in_session:
        res.append(("paper", "OK" if p else "NG", f"1R締切前 proc={len(p)}"))
    else:
        res.append(("paper", "SKIP", f"開催時間外 今日{n}件"))
    con.close()

    # 4. 画面（/ は /pc と同じ画面。/m は 2026-12-14 から / へ転送）
    s1, _ = http_ok("/")
    s2, body = http_ok("/m/board")
    if in_session:
        ok = s1 == 200 and s2 == 200
        res.append(("画面", "OK" if ok else "NG", f"/={s1} /m/board={s2}"))
    else:
        res.append(("画面", "SKIP", f"開催時間外 /={s1}"))

    ng = [r for r in res if r[1] == "NG"]
    line = f"{t:%Y-%m-%d %H:%M} " + " | ".join(f"{k}:{s}" for k, s, _ in res)
    print(line)
    for r in res:
        print(f"  {r[0]:<6} {r[1]:<4} {r[2]}")
    with open(os.path.join(ROOT, "monitor", "health.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")

    # 通知: 状態が変わった時だけ（NG発生・NG内容変化・復旧）
    lastf = os.path.join(ROOT, "monitor", "health_last.json")
    prev = {}
    if os.path.exists(lastf):
        try:
            prev = json.load(open(lastf, encoding="utf-8"))
        except Exception:
            prev = {}
    sig = sorted(k for k, _, _ in ng)
    changed = prev.get("date") != today or prev.get("ng") != sig
    json.dump({"date": today, "ng": sig, "at": t.isoformat()}, open(lastf, "w", encoding="utf-8"), ensure_ascii=False)

    if a.notify and changed and (ng or prev.get("ng")):
        if ng:
            msg = "⚠ 見張り: 自動実行に異常\n" + "\n".join(f"・{k} NG（{d}）" for k, _, d in ng)
        else:
            msg = "✅ 見張り: 復旧を確認（全項目OK）"
        notify(msg)


def notify(msg):
    try:
        cfg = json.load(open(os.path.join(ROOT, "alert_config.json"), encoding="utf-8"))
        url = cfg.get("monitor_webhook") or cfg["discord_webhook"]
        req = urllib.request.Request(url, data=json.dumps({"content": msg}).encode(),
                                     headers={"Content-Type": "application/json", "User-Agent": "suimen-monitor"})
        urllib.request.urlopen(req, timeout=15)
        print("notified", flush=True)
    except Exception as e:
        print("notify failed:", e, flush=True)


if __name__ == "__main__":
    main()
