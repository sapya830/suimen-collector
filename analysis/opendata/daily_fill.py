"""Open API による本番 suimen.db の結果補完（日次）。
1) 直近 N 日分の Open API JSON を取得（fetch_openapi.py）→ opendata.db に取込（ingest_openapi.py）
2) 本番 suimen.db で「結果が1行も無い」「直前情報が無い」レースだけ追加（既存行は上書きしない）
3) 同期間で本番と Open API の両方にある結果を突合し、一致率を出す（補完データの信頼性確認）
使い方（リポジトリ直下で）:
  python analysis/opendata/daily_fill.py [--days 3] [--apply] [--no-fetch]
  --apply なし＝本番DBは読み取りのみ（件数と突合だけ表示）。
追加した race_id は analysis/opendata/fill_logs/filled_<日時>.json（取り消し用）、
実行ごとの要約は analysis/opendata/fill_logs/daily_fill.log に追記。"""
import json, sqlite3, subprocess, sys, time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OD = ROOT / "analysis/opendata"
LOGDIR = OD / "fill_logs"; LOGDIR.mkdir(exist_ok=True)
APPLY = "--apply" in sys.argv
NOFETCH = "--no-fetch" in sys.argv
DAYS = int(sys.argv[sys.argv.index("--days") + 1]) if "--days" in sys.argv else 3
RANK = {"エ": "S0", "不": "S0", "失": "S0", "沈": "S0", "落": "S0", "転": "S0", "妨": "S1", "欠": "K0", "_": "00"}
PY = sys.executable
today = date.today()
d0, d1 = today - timedelta(days=DAYS), today - timedelta(days=1)
out = {"at": datetime.now().isoformat(timespec="seconds"), "apply": APPLY, "range": [d0.isoformat(), d1.isoformat()]}

def say(*a):
    print(*a, flush=True)

# 1) 取得・取込
if not NOFETCH:
    r = subprocess.run([PY, str(OD / "fetch_openapi.py"), d0.isoformat(), d1.isoformat()], cwd=ROOT, capture_output=True, text=True, timeout=300)
    say(r.stdout.strip()[-800:]); out["fetch_rc"] = r.returncode
    d = d0
    while d <= d1:
        f = ROOT / f"data/opendata/raw/{d:%Y%m%d}.json.gz"
        if f.exists():
            r = subprocess.run([PY, str(OD / "ingest_openapi.py"), f.name], cwd=ROOT, capture_output=True, text=True, timeout=600)
            out.setdefault("ingest_rc", []).append(r.returncode)
            if r.returncode: say("ingest error", f.name, r.stderr[-500:])
        d += timedelta(days=1)

# 2) 本番DBとの差分
uri = f"file:{ROOT/'suimen.db'}" + ("" if APPLY else "?mode=ro")
c = sqlite3.connect(uri, uri=True, timeout=300); c.execute("PRAGMA busy_timeout=300000")
c.execute(f"ATTACH 'file:{OD/'opendata.db'}?mode=ro' AS o")
c.execute("""CREATE TEMP TABLE m AS SELECT r.id sid, x.id xid, r.race_date d, r.jcd j, r.race_no n FROM race r JOIN o.race x
  ON x.race_date=r.race_date AND x.jcd=r.jcd AND x.race_no=r.race_no WHERE r.race_date BETWEEN ? AND ?""", (d0.isoformat(), d1.isoformat()))
need_res = c.execute("""SELECT sid, xid, d, j FROM m WHERE NOT EXISTS(SELECT 1 FROM result WHERE race_id=sid)
  AND EXISTS(SELECT 1 FROM o.result WHERE race_id=xid AND place_number IS NOT NULL)""").fetchall()
need_bef = c.execute("""SELECT sid, xid FROM m WHERE NOT EXISTS(SELECT 1 FROM before_entry WHERE race_id=sid)
  AND NOT EXISTS(SELECT 1 FROM before_info WHERE race_id=sid) AND EXISTS(SELECT 1 FROM o.before_entry WHERE race_id=xid AND exhibition IS NOT NULL)""").fetchall()
no_race = c.execute("""SELECT COUNT(*) FROM o.race x WHERE x.race_date BETWEEN ? AND ? AND NOT EXISTS(
  SELECT 1 FROM race r WHERE r.race_date=x.race_date AND r.jcd=x.jcd AND r.race_no=x.race_no)
  AND EXISTS(SELECT 1 FROM o.result WHERE race_id=x.id AND place_number IS NOT NULL)""", (d0.isoformat(), d1.isoformat())).fetchone()[0]
by = {}
for _, _, d, j in need_res: by.setdefault(f"{d} jcd{j:02d}", 0); by[f"{d} jcd{j:02d}"] += 1
out.update(need_result=len(need_res), need_before=len(need_bef), od_only_races=no_race, need_result_by_day_venue=by)

# 3) 両方にあるレースの突合（1着艇・3連単払戻）
cmp = c.execute("""SELECT COUNT(*),
  SUM((SELECT lane FROM result WHERE race_id=sid AND rank='01' LIMIT 1) = (SELECT lane FROM o.result WHERE race_id=xid AND place_number=1 LIMIT 1)),
  SUM((SELECT amount FROM payout WHERE race_id=sid AND bet_type='3t' LIMIT 1) = (SELECT amount FROM o.payout WHERE race_id=xid AND bet_type='3t' AND seq=0))
  FROM m WHERE EXISTS(SELECT 1 FROM result WHERE race_id=sid AND rank='01') AND EXISTS(SELECT 1 FROM o.result WHERE race_id=xid AND place_number=1)""").fetchone()
out["check"] = {"races_both": cmp[0], "winner_match": cmp[1], "payout3t_match": cmp[2]}
say(json.dumps({k: v for k, v in out.items() if k != "need_result_by_day_venue"}, ensure_ascii=False))
for k, v in sorted(by.items()): say(" ", k, v)

if APPLY and (need_res or need_bef):
    log = {"at": out["at"], "result_race_ids": [], "before_race_ids": []}
    for sid, xid, _, _ in need_res:
        for ln, rank, reg, name, ec, st, km, ex in c.execute("SELECT x.lane, x.rank, x.reg_no, x.name, x.entry_course, x.start_timing, x.kimarite, b.exhibition FROM o.result x LEFT JOIN o.before_entry b ON b.race_id=x.race_id AND b.lane=x.lane WHERE x.race_id=?", (xid,)).fetchall():
            c.execute("INSERT OR IGNORE INTO result(race_id,lane,rank,reg_no,name,entry_course,start_timing,kimarite,exhibition) VALUES(?,?,?,?,?,?,?,?,?)",
                      (sid, ln, RANK.get(rank, rank), reg, name, ec, st, km, ex))
        for bt, combo, amt in c.execute("SELECT bet_type, combo, amount FROM o.payout WHERE race_id=? AND seq=0 AND bet_type IN ('3t','3f','2t','2f')", (xid,)).fetchall():
            c.execute("INSERT OR IGNORE INTO payout(race_id,bet_type,combo,amount) VALUES(?,?,?,?)", (sid, bt, combo, amt))
        rc = c.execute("SELECT weather, wind_dir, wind_speed_m, wave_cm FROM o.race_condition WHERE race_id=?", (xid,)).fetchone()
        if rc: c.execute("INSERT OR IGNORE INTO race_condition(race_id,weather,wind_dir,wind_speed_m,wave_cm) VALUES(?,?,?,?,?)", (sid, *rc))
        log["result_race_ids"].append(sid)
    for sid, xid in need_bef:
        bi = c.execute("SELECT temp_c, weather, wind_speed_m, wind_dir_code, wind_dir, water_temp_c, wave_cm FROM o.before_info WHERE race_id=?", (xid,)).fetchone()
        if bi: c.execute("INSERT OR IGNORE INTO before_info(race_id,temp_c,weather,wind_speed_m,wind_dir_code,wind_dir,water_temp_c,wave_cm,fetched_at) VALUES(?,?,?,?,?,?,?,?,'openapi')", (sid, *bi))
        for row in c.execute("SELECT lane, exhibition, tilt, weight_kg, ex_course, ex_st FROM o.before_entry WHERE race_id=?", (xid,)).fetchall():
            c.execute("INSERT OR IGNORE INTO before_entry(race_id,lane,exhibition,tilt,weight_kg,ex_course,ex_st) VALUES(?,?,?,?,?,?,?)", (sid, *row))
        log["before_race_ids"].append(sid)
    c.commit()
    f = LOGDIR / f"filled_{datetime.now():%Y%m%d_%H%M}.json"; f.write_text(json.dumps(log))
    out["filled_file"] = f.name
    say("applied", len(log["result_race_ids"]), len(log["before_race_ids"]), f.name)
c.close()
with open(LOGDIR / "daily_fill.log", "a", encoding="utf-8") as fp:
    fp.write(json.dumps(out, ensure_ascii=False) + "\n")
