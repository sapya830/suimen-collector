"""締切連動スケジューラ。

各レースの締切(close_at, 番組表Bに記載)を基準に、締切が近いレースほど
高頻度でオッズを取得する。全24場が同時開催でも、締切は数分おきに連続するため
「次に締切が来るレース」を優先度付きで捌く。

方針(既定):
  T-30分〜T-10分: 5分間隔
  T-10分〜T-3分 : 2分間隔
  T-3分 〜T-2分 : 30秒間隔
  T-2分 〜T-0分 : 10秒間隔（2026-12-08追加: 締切直前のオッズ変化を細かく記録）
  T-3分以降は3連単に加えて単勝・複勝も取得（2026-12-09追加）
  T-4.5〜2.5分に2連単/2連複を1回、手が空いた巡でのみ取得（2026-12-11追加）
  → T-3.5〜2.5分に必ず1回（2026-12-13）→ 締切2分前以内の取得の直後に優先、巡回中も判定（2026-12-16）
  T-330〜255秒に、締切420秒前より後の3連単が無ければ3連単を1枚（2026-12-16、t3' の確保）
  締切後       : 確定オッズを1回取得して打ち切り
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .db import connect
from .realtime import snapshot_race, snapshot_before, DEFAULT_BET_TYPES

# 直前情報(展示・進入・気象)は展示航走後に公開される。締切T-この分以内で一度だけ取得。
# 2026-12-10: 15→25分。締切15分前の1回目で既に公開済みのレースが大半だったため。
# 締切15分より前は2分間隔、15分以内は1分間隔で再試行（オッズ取得への影響を抑える）。
BEFORE_WINDOW_MIN = 25
BEFORE_RETRY_EARLY_SEC = 120
BEFORE_RETRY_SEC = 60

# 2026-12-10: 締切後、公式の結果ページから着順・払戻を先に取り込む（K取込は当日中に出ないことがある）。
# 締切 RESULT_FROM_MIN 分後〜RESULT_UNTIL_MIN 分後の間、60秒ごとに1レースずつ試す。
RESULT_FROM_MIN = 4
RESULT_UNTIL_MIN = 40
RESULT_RETRY_SEC = 60

# 定期ポーリングはモデルが使う3連単のみ(1ページ, 約10-12秒)に絞り、
# 締切後の確定取得で全7券種(5ページ)を必ず記録する。
POLL_BET_TYPES = ("3t",)
# 2026-12-09追加: 締切3分前以降は単勝・複勝(同一ページ1枚)も取得する。
# 単勝オッズの歪み（確定オッズ上の1号艇・クロスプール）を締切前オッズで検証するため。
LATE_EXTRA_BET_TYPES = ("win", "place")
LATE_EXTRA_MIN = 3
# 2026-12-11追加: 2連単/2連複ページ(1枚, 約10秒)を締切2.5〜4.5分前に1回だけ取得する。
# 手が空いた巡(取得予定が無く、締切2.5分以内のレースも無い)でのみ行い、既存の取得を押しのけない。
# 券種間の歪み（3連単逆算確率×2連複オッズ）を締切前オッズで検証するため。混雑時は取れないレースがあってよい。
# 2026-12-13変更（saku承認）: 締切3.5〜2.5分前に必ず1回へ。空き巡だけだと昼の混雑時に1件も取れなかった（12/12: 168R中38R）。
# ライブ取得（締切2分前以内が最優先）の後に、1巡あたり1件だけ行う。締切が近いレースから。
PRE_2TF_BET_TYPES = ("2t", "2f")
PRE_2TF_FROM_MIN = 3.5
PRE_2TF_UNTIL_MIN = 2.5
FINAL_BET_TYPES = DEFAULT_BET_TYPES

# 2026-12-16 収集修正（saku 承認 2026-12-16 00:00 JST、reports/change_2026-12-16_collect_fix_cq.md）。
# どちらも False にすると 2026-12-13 版の動きに戻る（次回の起動から）。
# 修正1: 2連単/2連複の締切前1回取得を「締切2分前以内の取得の直後・ほかの場より前」に行い、
#        ほかの場を1ページ取るたびに対象を判定し直す（巡回1回が60秒を超えても窓を取り逃がさない）。
#        窓は変えない（締切210〜150秒前）。失敗または15通りそろわない時だけ、締切165秒前より前なら1回取り直す。
PRE2TF_INTERLEAVE = True
PRE2TF_RETRY_UNTIL_SEC = 165
# 修正2: 締切330〜255秒前のレースで、締切420秒前より後に取った3連単が無ければ3連単を1枚取る（t3' の確保）。
#        順番は修正1と同じ位置（2連複の後、ほかの場より前）。失敗時だけ締切255秒前より前なら1回取り直す。
T3P_GUARD = True
T3P_FROM_SEC = 330
T3P_UNTIL_SEC = 255
T3P_NEED_AFTER_SEC = 420
PRIORITY_MAX_TRIES = 2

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
    if minutes_to_close > 2:
        return 30                  # 30秒
    if minutes_to_close > -1:      # 締切直後まで
        return 10                  # 10秒（実際は取得時間とPOLITE間隔で律速）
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
    last_extra: float = 0.0
    result_done: bool = False
    last_result_try: float = 0.0
    pre2tf_done: bool = False
    pre2tf_tries: int = 0
    t3p_done: bool = False
    t3p_tries: int = 0
    last_3t: datetime | None = None   # 3連単を最後に取り終えた時刻（ローカル時刻）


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
    try:
        have = {r[0] for r in conn.execute(
            "SELECT DISTINCT race_id FROM result WHERE race_id IN (SELECT id FROM race WHERE race_date=?)",
            (d.isoformat(),))}
        for t in targets:
            t.result_done = t.race_id in have
    except Exception:
        pass
    if verbose:
        print(f"targets loaded: {len(targets)} races for {d}")

    while True:
        now = datetime.now()
        pending = [t for t in targets if not t.finalized]
        # 結果待ち（締切後 RESULT_UNTIL_MIN 分以内で未取得）が残っている間は終了しない
        res_wait = [t for t in targets if not t.result_done
                    and (now - t.close_dt).total_seconds() / 60.0 <= RESULT_UNTIL_MIN]
        if not pending and not res_wait:
            if verbose:
                print("all races finalized")
            break

        def mins_of(t):
            return (t.close_dt - now).total_seconds() / 60.0

        did_work = False

        # ---- フェーズ1: ライブ(締切前)を締切が近い順に。ここが常に最優先 ----
        # 2026-12-09: 締切2分前以内(urgent)を最優先。urgentがある巡は、他のライブ作業は1件だけ、
        # 確定取得(5ページ≒60秒)は後回し(締切6分超でバックログ扱い→手が空いたときに取得)。
        live = sorted([t for t in pending if mins_of(t) >= -1], key=lambda t: t.close_dt)
        urgent = [t for t in live if -1 <= mins_of(t) <= 2]
        others = [t for t in live if not (-1 <= mins_of(t) <= 2)]

        def work(t) -> bool:
            did = False
            mins = mins_of(t)
            # 直前情報: 展示が未発表(0艇)のうちは完了扱いにせず60秒間隔で再試行
            if not t.before_done and -2 <= mins <= BEFORE_WINDOW_MIN \
               and time.monotonic() - t.last_before_try >= (BEFORE_RETRY_EARLY_SEC if mins > 15 else BEFORE_RETRY_SEC):
                t.last_before_try = time.monotonic()
                try:
                    n = snapshot_before(conn, t.race_id, t.jcd, t.rno, t.hd)
                    did = True
                    if n > 0:
                        t.before_done = True
                        if verbose:
                            print(f"[before] {datetime.now():%H:%M:%S} {t.jcd:02d} {t.rno}R  T{mins:+.0f}min  展示{n}艇", flush=True)
                    elif verbose:
                        print(f"[before] {datetime.now():%H:%M:%S} {t.jcd:02d} {t.rno}R  T{mins:+.0f}min  展示未発表→再試行待ち", flush=True)
                except Exception as e:
                    if verbose:
                        print(f"[before] {datetime.now():%H:%M:%S} {t.jcd:02d} {t.rno}R  skip ({e})", flush=True)
            interval = poll_interval_sec(mins)
            if interval is not None and time.monotonic() - t.last_poll >= interval:
                extra = mins <= LATE_EXTRA_MIN and time.monotonic() - t.last_extra >= 60
                bts = POLL_BET_TYPES + (LATE_EXTRA_BET_TYPES if extra else ())
                _t0 = time.monotonic()
                res = snapshot_race(conn, t.race_id, t.jcd, t.rno, t.hd, bet_types=bts)
                t.last_poll = time.monotonic()
                t.last_3t = datetime.now()
                if extra:
                    t.last_extra = t.last_poll
                did = True
                if verbose:
                    print(f"[poll] {datetime.now():%H:%M:%S} {t.jcd:02d} {t.rno}R  T{mins:+.1f}min  {res}  {t.last_poll - _t0:.1f}s", flush=True)
            return did

        # ---- 2026-12-16 優先枠（修正1: 2連複、修正2: t3'）。締切2分前以内の取得の直後と、ほかの場を1ページ取るたびに判定 ----
        def secs_left(t):
            return (t.close_dt - datetime.now()).total_seconds()

        def pre2tf_due(t):
            if t.pre2tf_done or t.pre2tf_tries >= PRIORITY_MAX_TRIES or t.finalized:
                return False
            s = secs_left(t)
            lo = PRE_2TF_UNTIL_MIN * 60 if t.pre2tf_tries == 0 else PRE2TF_RETRY_UNTIL_SEC
            return lo < s <= PRE_2TF_FROM_MIN * 60

        def t3p_due(t):
            if t.t3p_done or t.t3p_tries >= PRIORITY_MAX_TRIES or t.finalized:
                return False
            s = secs_left(t)
            if not (T3P_UNTIL_SEC < s <= T3P_FROM_SEC):
                return False
            if t.last_3t is not None and (t.close_dt - t.last_3t).total_seconds() <= T3P_NEED_AFTER_SEC:
                t.t3p_done = True      # 締切420秒前より後の3連単が既にある
                return False
            return True

        def priority_soon(extra_sec) -> bool:
            """長い取得（確定オッズ約60秒・結果ページ）を始めると、まだ取っていない2連複・t3' の窓を
            丸ごと通り過ぎるおそれがあるか（2026-12-16）。スイッチが両方 False なら常に False。"""
            for t in pending:
                s = secs_left(t)
                if PRE2TF_INTERLEAVE and not t.pre2tf_done and t.pre2tf_tries < PRIORITY_MAX_TRIES \
                   and PRE_2TF_UNTIL_MIN * 60 < s <= PRE_2TF_FROM_MIN * 60 + extra_sec:
                    return True
                if T3P_GUARD and not t.t3p_done and t.t3p_tries < PRIORITY_MAX_TRIES \
                   and T3P_UNTIL_SEC < s <= T3P_FROM_SEC + extra_sec \
                   and (t.last_3t is None or (t.close_dt - t.last_3t).total_seconds() > T3P_NEED_AFTER_SEC):
                    return True
            return False

        def priority_step() -> bool:
            did = False
            if PRE2TF_INTERLEAVE:
                try:
                    c2 = sorted([t for t in pending if pre2tf_due(t)], key=lambda t: t.close_dt)
                    for t in c2[:1]:
                        t.pre2tf_tries += 1
                        did = True
                        s0 = secs_left(t)
                        try:
                            _t0 = time.monotonic()
                            res = snapshot_race(conn, t.race_id, t.jcd, t.rno, t.hd, bet_types=PRE_2TF_BET_TYPES)
                            ok = res.get("2f", 0) >= 15
                            if ok or t.pre2tf_tries >= PRIORITY_MAX_TRIES:
                                t.pre2tf_done = True
                            if verbose:
                                print(f"[pre2tf] {datetime.now():%H:%M:%S} {t.jcd:02d} {t.rno}R  T{s0 / 60:+.1f}min  {res}  {time.monotonic() - _t0:.1f}s  try{t.pre2tf_tries}{'' if ok else ' 15通りそろわず'}", flush=True)
                        except Exception as e:
                            if t.pre2tf_tries >= PRIORITY_MAX_TRIES:
                                t.pre2tf_done = True
                            if verbose:
                                print(f"[pre2tf] {datetime.now():%H:%M:%S} {t.jcd:02d} {t.rno}R  skip try{t.pre2tf_tries} ({e})", flush=True)
                except Exception as e:
                    if verbose:
                        print(f"[pre2tf] {datetime.now():%H:%M:%S} 判定エラー ({e})", flush=True)
            if T3P_GUARD:
                try:
                    c3 = sorted([t for t in pending if t3p_due(t)], key=lambda t: t.close_dt)
                    for t in c3[:1]:
                        t.t3p_tries += 1
                        did = True
                        s0 = secs_left(t)
                        try:
                            _t0 = time.monotonic()
                            res = snapshot_race(conn, t.race_id, t.jcd, t.rno, t.hd, bet_types=POLL_BET_TYPES)
                            t.last_poll = time.monotonic()
                            t.last_3t = datetime.now()
                            t.t3p_done = True
                            if verbose:
                                print(f"[t3p] {datetime.now():%H:%M:%S} {t.jcd:02d} {t.rno}R  T{s0 / 60:+.1f}min  {res}  {time.monotonic() - _t0:.1f}s  try{t.t3p_tries}", flush=True)
                        except Exception as e:
                            if t.t3p_tries >= PRIORITY_MAX_TRIES:
                                t.t3p_done = True
                            if verbose:
                                print(f"[t3p] {datetime.now():%H:%M:%S} {t.jcd:02d} {t.rno}R  skip try{t.t3p_tries} ({e})", flush=True)
                except Exception as e:
                    if verbose:
                        print(f"[t3p] {datetime.now():%H:%M:%S} 判定エラー ({e})", flush=True)
            return did

        for t in urgent:
            did_work |= work(t)
        if PRE2TF_INTERLEAVE or T3P_GUARD:
            did_work |= priority_step()
        budget = 1 if urgent else len(others)
        for t in others:
            if budget <= 0:
                break
            if work(t):
                did_work = True
                budget -= 1
                if PRE2TF_INTERLEAVE or T3P_GUARD:
                    priority_step()

        # ---- フェーズ1b: 2連単/2連複の締切前1回取得（2026-12-11、12-13 に「空き巡だけ」をやめ必ず1回へ）。1巡1件 ----
        # 2026-12-16: PRE2TF_INTERLEAVE=True のときは上の優先枠で取るので、ここは使わない。
        if not PRE2TF_INTERLEAVE:
            c2 = [t for t in live if not t.pre2tf_done and PRE_2TF_UNTIL_MIN < mins_of(t) <= PRE_2TF_FROM_MIN]
            for t in c2[:1]:
                t.pre2tf_done = True
                did_work = True
                try:
                    _t0 = time.monotonic()
                    res = snapshot_race(conn, t.race_id, t.jcd, t.rno, t.hd, bet_types=PRE_2TF_BET_TYPES)
                    if verbose:
                        print(f"[pre2tf] {datetime.now():%H:%M:%S} {t.jcd:02d} {t.rno}R  T{mins_of(t):+.1f}min  {res}  {time.monotonic() - _t0:.1f}s", flush=True)
                except Exception as e:
                    if verbose:
                        print(f"[pre2tf] {datetime.now():%H:%M:%S} {t.jcd:02d} {t.rno}R  skip ({e})", flush=True)

        # ---- フェーズ2: 直近確定(締切1〜6分後)の確定オッズ。新しい順（urgent中は後回し） ----
        # 確定取得は約60秒かかるので、締切3.5分以内のレースがある間は始めない
        if not any(-1 <= mins_of(t) <= 3.5 for t in live) and not priority_soon(70):
            fresh = sorted([t for t in pending if -FRESH_FINAL_MIN <= mins_of(t) < -1],
                           key=lambda t: t.close_dt, reverse=True)
            for t in fresh[:1]:
                snapshot_race(conn, t.race_id, t.jcd, t.rno, t.hd, bet_types=FINAL_BET_TYPES)
                t.finalized = True
                did_work = True
                if verbose:
                    print(f"[final] {datetime.now():%H:%M:%S} {t.jcd:02d} {t.rno}R", flush=True)

        # ---- フェーズ2b: 結果ページ（締切4〜40分後、未取得）。新しい順に1件。締切3.5分以内のレースがある間は休む ----
        if not any(-1 <= mins_of(t) <= 3.5 for t in live) and not priority_soon(30):
            cands = sorted([t for t in targets if not t.result_done
                            and -RESULT_UNTIL_MIN <= mins_of(t) <= -RESULT_FROM_MIN
                            and time.monotonic() - t.last_result_try >= RESULT_RETRY_SEC],
                           key=lambda t: t.close_dt, reverse=True)
            for t in cands[:1]:
                t.last_result_try = time.monotonic()
                did_work = True
                try:
                    from .realtime import _polite_get
                    from .config import OWPC
                    from .parse_result import parse_result, store_result
                    res = parse_result(_polite_get(OWPC + f"/raceresult?rno={t.rno}&jcd={t.jcd:02d}&hd={t.hd}"))
                    if res:
                        store_result(conn, t.race_id, res)
                        t.result_done = True
                        if verbose:
                            p3 = res["payouts"].get("3t")
                            print(f"[result] {datetime.now():%H:%M:%S} {t.jcd:02d} {t.rno}R  {p3[0] if p3 else '-'} {p3[1] if p3 else ''}円", flush=True)
                    elif verbose:
                        print(f"[result] {datetime.now():%H:%M:%S} {t.jcd:02d} {t.rno}R  未掲載→再試行待ち", flush=True)
                except Exception as e:
                    if verbose:
                        print(f"[result] {datetime.now():%H:%M:%S} {t.jcd:02d} {t.rno}R  skip ({e})", flush=True)

        # ---- フェーズ3: バックログ(起動前に締切済みの古いレース)。 ----
        # 確定オッズは変化しないので急がない。ライブ作業がなかった巡にだけ
        # 新しい順に1件消化し、ライブの取得間隔を絶対にブロックしない。
        if not did_work and not any(-1 <= mins_of(t) <= 3.5 for t in live) and not priority_soon(70):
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
