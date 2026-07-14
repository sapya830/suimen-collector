"""締切連動スケジューラ。

各レースの締切(close_at, 番組表Bに記載)を基準に、締切が近いレースほど
高頻度でオッズを取得する。全24場が同時開催でも、締切は数分おきに連続するため
「次に締切が来るレース」を優先度付きで捌く。

方針(既定):
  T-30分〜T-10分: 5分間隔
  T-10分〜T-3分 : 2分間隔
  T-3分 〜T-0分 : 30秒間隔
  締切後       : 確定オッズを1回取得して打ち切り
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .db import connect
from .realtime import snapshot_race, snapshot_before, DEFAULT_BET_TYPES

# 直前情報(展示・進入・気象)は展示航走後に公開される。締切T-この分以内で一度だけ取得。
BEFORE_WINDOW_MIN = 15

# 定期ポーリングはモデルが使う3連単のみ(1ページ, 約10-12秒)に絞り、
# 締切後の確定取得で全7券種(5ページ)を必ず記録する。
POLL_BET_TYPES = ("3t",)
FINAL_BET_TYPES = DEFAULT_BET_TYPES

# 締切からこの分数以内なら「直近確定」として優先的に確定オッズを取る。
# それより古いものはバックログとして、ライブ作業がない巡でのみ1件ずつ消化する。
FRESH_FINAL_MIN = 6

JST = None  # 環境のローカル時刻をJST運用する前提（必要なら zoneinfo で厳密化）


def poll_interval_sec(minutes_to_close: float) -> float | None:
    """締切までの分数から取得間隔(秒)を返す。None=対象外(取得停止)。"""
    if minutes_to_close > 30:
        return None                # まだ早い
    if minutes_to_close > 10:
        return 300                 # 5分
    if minutes_to_close > 3:
        return 120                 # 2分
    if minutes_to_close > -1:      # 締切直後まで
        return 30                  # 30秒
    return None                    # 締切完了


@dataclass
class Target:
    race_id: int
    jcd: int
    rno: int
    hd: str          # YYYYMMDD
    close_dt: datetime
    last_poll: float = 0.0
    finalized: bool = False
    before_done: bool = False
    last_before_try: float = 0.0


def load_targets(conn, d: date) -> list[Target]:
    """指定日の締切時刻付きレースを読み込む。"""
    hd = d.strftime("%Y%m%d")
    rows = conn.execute(
        """SELECT id, jcd, race_no, close_at FROM race
           WHERE race_date=? AND close_at IS NOT NULL""",
        (d.isoformat(),),
    ).fetchall()
    targets = []
    for r in rows:
        hh, mm = r["close_at"].split(":")
        close_dt = datetime.combine(d, datetime.min.time()).replace(
            hour=int(hh), minute=int(mm))
        targets.append(Target(r["id"], r["jcd"], r["race_no"], hd, close_dt))
    return targets


def run(d: date | None = None, once: bool = False, verbose: bool = True) -> None:
    """スケジューラ本体。once=Trueなら1巡だけで抜ける(検証用)。"""
    d = d or date.today()
    conn = connect()
    targets = load_targets(conn, d)
    if verbose:
        print(f"targets loaded: {len(targets)} races for {d}")

    while True:
        now = datetime.now()
        pending = [t for t in targets if not t.finalized]
        if not pending:
            if verbose:
                print("all races finalized")
            break

        def mins_of(t):
            return (t.close_dt - now).total_seconds() / 60.0

        did_work = False

        # ---- フェーズ1: ライブ(締切前)を締切が近い順に。ここが常に最優先 ----
        live = sorted([t for t in pending if mins_of(t) >= -1], key=lambda t: t.close_dt)
        for t in live:
            mins = mins_of(t)
            # 直前情報: 展示が未発表(0艇)のうちは完了扱いにせず60秒間隔で再試行
            if not t.before_done and -2 <= mins <= BEFORE_WINDOW_MIN \
               and time.monotonic() - t.last_before_try >= 60:
                t.last_before_try = time.monotonic()
                try:
                    n = snapshot_before(conn, t.race_id, t.jcd, t.rno, t.hd)
                    did_work = True
                    if n > 0:
                        t.before_done = True
                        if verbose:
                            print(f"[before] {t.jcd:02d} {t.rno}R  T{mins:+.0f}min  展示{n}艇")
                    elif verbose:
                        print(f"[before] {t.jcd:02d} {t.rno}R  T{mins:+.0f}min  展示未発表→再試行待ち")
                except Exception as e:
                    if verbose:
                        print(f"[before] {t.jcd:02d} {t.rno}R  skip ({e})")
            interval = poll_interval_sec(mins)
            if interval is not None and time.monotonic() - t.last_poll >= interval:
                res = snapshot_race(conn, t.race_id, t.jcd, t.rno, t.hd,
                                    bet_types=POLL_BET_TYPES)
                t.last_poll = time.monotonic()
                did_work = True
                if verbose:
                    print(f"[poll] {t.jcd:02d} {t.rno}R  T{mins:+.0f}min  {res}")

        # ---- フェーズ2: 直近確定(締切1〜6分後)の確定オッズ。新しい順 ----
        fresh = sorted([t for t in pending if -FRESH_FINAL_MIN <= mins_of(t) < -1],
                       key=lambda t: t.close_dt, reverse=True)
        for t in fresh:
            snapshot_race(conn, t.race_id, t.jcd, t.rno, t.hd, bet_types=FINAL_BET_TYPES)
            t.finalized = True
            did_work = True
            if verbose:
                print(f"[final] {t.jcd:02d} {t.rno}R")

        # ---- フェーズ3: バックログ(起動前に締切済みの古いレース)。 ----
        # 確定オッズは変化しないので急がない。ライブ作業がなかった巡にだけ
        # 新しい順に1件消化し、ライブの取得間隔を絶対にブロックしない。
        if not did_work:
            backlog = sorted([t for t in pending if mins_of(t) < -FRESH_FINAL_MIN],
                             key=lambda t: t.close_dt, reverse=True)
            if backlog:
                t = backlog[0]
                snapshot_race(conn, t.race_id, t.jcd, t.rno, t.hd,
                              bet_types=FINAL_BET_TYPES)
                t.finalized = True
                did_work = True
                if verbose:
                    remain = len(backlog) - 1
                    print(f"[backlog] {t.jcd:02d} {t.rno}R 確定取得 (残り{remain})")

        if once:
            break
        time.sleep(10 if not did_work else 1)
    conn.close()


if __name__ == "__main__":
    import sys
    day = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today()
    run(day, once=("--once" in sys.argv))
