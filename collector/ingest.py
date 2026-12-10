"""パース済みB/KデータをDBへ投入（冪等）。"""
from __future__ import annotations

import sqlite3

from .db import connect, init_db, upsert_race
from .parse_b import parse_b_bytes
from .parse_k import parse_k_bytes
from .parse_fan import parse_fan_bytes


def ingest_b(conn: sqlite3.Connection, race_date: str, raw: bytes) -> int:
    """番組表(B)を投入。戻り値=投入レース数。"""
    venues = parse_b_bytes(raw)
    n = 0
    for v in venues:
        for r in v.races:
            rid = upsert_race(conn, race_date, v.jcd, r.race_no,
                              grade_class=r.grade_class, distance_m=r.distance_m,
                              pit_fixed=r.pit_fixed, close_at=r.close_at)
            for e in r.entries:
                conn.execute(
                    """INSERT INTO program_entry
                       (race_id,lane,reg_no,name,age,branch,weight,grade,
                        nat_win,nat_top2,loc_win,loc_top2,motor_no,motor_top2,
                        boat_no,boat_top2,hayami)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(race_id,lane) DO UPDATE SET
                        reg_no=excluded.reg_no,name=excluded.name,age=excluded.age,
                        branch=excluded.branch,weight=excluded.weight,grade=excluded.grade,
                        nat_win=excluded.nat_win,nat_top2=excluded.nat_top2,
                        loc_win=excluded.loc_win,loc_top2=excluded.loc_top2,
                        motor_no=excluded.motor_no,motor_top2=excluded.motor_top2,
                        boat_no=excluded.boat_no,boat_top2=excluded.boat_top2,
                        hayami=excluded.hayami""",
                    (rid, e.lane, e.reg_no, e.name, e.age, e.branch, e.weight, e.grade,
                     e.nat_win, e.nat_top2, e.loc_win, e.loc_top2, e.motor_no, e.motor_top2,
                     e.boat_no, e.boat_top2, e.hayami),
                )
            n += 1
    conn.commit()
    return n


def ingest_k(conn: sqlite3.Connection, race_date: str, raw: bytes) -> int:
    """競走成績(K)を投入。戻り値=投入レース数。"""
    venues = parse_k_bytes(raw)
    n = 0
    for v in venues:
        for r in v.races:
            rid = upsert_race(conn, race_date, v.jcd, r.race_no,
                              grade_class=r.grade_class, distance_m=r.distance_m,
                              pit_fixed=r.pit_fixed)
            conn.execute(
                """INSERT INTO race_condition(race_id,weather,wind_dir,wind_speed_m,wave_cm)
                   VALUES(?,?,?,?,?)
                   ON CONFLICT(race_id) DO UPDATE SET
                    weather=excluded.weather,wind_dir=excluded.wind_dir,
                    wind_speed_m=excluded.wind_speed_m,wave_cm=excluded.wave_cm""",
                (rid, r.weather, r.wind_dir, r.wind_speed_m, r.wave_cm),
            )
            for res in r.results:
                conn.execute(
                    """INSERT INTO result
                       (race_id,lane,rank,reg_no,name,motor_no,boat_no,
                        exhibition,entry_course,start_timing,race_time,kimarite)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(race_id,lane) DO UPDATE SET
                        rank=excluded.rank,reg_no=excluded.reg_no,name=excluded.name,
                        motor_no=excluded.motor_no,boat_no=excluded.boat_no,
                        exhibition=excluded.exhibition,entry_course=excluded.entry_course,
                        start_timing=excluded.start_timing,race_time=excluded.race_time,
                        kimarite=excluded.kimarite""",
                    (rid, res.lane, res.rank, res.reg_no, res.name, res.motor_no, res.boat_no,
                     res.exhibition, res.entry_course, res.start_timing, res.race_time,
                     (r.kimarite if res.rank == "01" else None)),
                )
            # [払戻金]サマリ由来の確定払戻を投入
            for bt, (combo, amount) in v.payouts.get(r.race_no, {}).items():
                conn.execute(
                    """INSERT INTO payout(race_id,bet_type,combo,amount)
                       VALUES(?,?,?,?)
                       ON CONFLICT(race_id,bet_type) DO UPDATE SET
                        combo=excluded.combo,amount=excluded.amount""",
                    (rid, bt, combo, amount),
                )
            n += 1
    conn.commit()
    return n


def ingest_fan(conn, raw: bytes, fan_file: str) -> int:
    """ファン手帳（期別成績）を racer / racer_course_stats へ upsert。戻り値=選手数。"""
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    racers = parse_fan_bytes(raw)
    for r in racers:
        conn.execute(
            """INSERT INTO racer
               (reg_no,name,name_kana,branch,grade,birth_era,birthdate,sex,age,
                height,weight,blood_type,win_rate,top2_rate,firsts,seconds,starts,
                final_cnt,champ_cnt,avg_st,prev_grade,prev2_grade,prev3_grade,
                prev_index,cur_index,period_year,period_no,calc_from,calc_to,
                training_period,hometown,no_course_l0,no_course_l1,no_course_k0,
                no_course_k1,fan_file,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(reg_no) DO UPDATE SET
                name=excluded.name,name_kana=excluded.name_kana,branch=excluded.branch,
                grade=excluded.grade,birth_era=excluded.birth_era,birthdate=excluded.birthdate,
                sex=excluded.sex,age=excluded.age,height=excluded.height,weight=excluded.weight,
                blood_type=excluded.blood_type,win_rate=excluded.win_rate,top2_rate=excluded.top2_rate,
                firsts=excluded.firsts,seconds=excluded.seconds,starts=excluded.starts,
                final_cnt=excluded.final_cnt,champ_cnt=excluded.champ_cnt,avg_st=excluded.avg_st,
                prev_grade=excluded.prev_grade,prev2_grade=excluded.prev2_grade,
                prev3_grade=excluded.prev3_grade,prev_index=excluded.prev_index,
                cur_index=excluded.cur_index,period_year=excluded.period_year,
                period_no=excluded.period_no,calc_from=excluded.calc_from,calc_to=excluded.calc_to,
                training_period=excluded.training_period,hometown=excluded.hometown,
                no_course_l0=excluded.no_course_l0,no_course_l1=excluded.no_course_l1,
                no_course_k0=excluded.no_course_k0,no_course_k1=excluded.no_course_k1,
                fan_file=excluded.fan_file,updated_at=excluded.updated_at""",
            (r.reg_no, r.name, r.name_kana, r.branch, r.grade, r.birth_era, r.birthdate,
             r.sex, r.age, r.height, r.weight, r.blood_type, r.win_rate, r.top2_rate,
             r.firsts, r.seconds, r.starts, r.final_cnt, r.champ_cnt, r.avg_st,
             r.prev_grade, r.prev2_grade, r.prev3_grade, r.prev_index, r.cur_index,
             r.period_year, r.period_no, r.calc_from, r.calc_to, r.training_period,
             r.hometown, r.no_course_l0, r.no_course_l1, r.no_course_k0, r.no_course_k1,
             fan_file, now),
        )
        for c in r.courses:
            conn.execute(
                """INSERT INTO racer_course_stats
                   (reg_no,course,entries,top2_rate,avg_st,avg_start_order,
                    firsts,seconds,thirds,fourths,fifths,sixths,
                    f_cnt,l0,l1,k0,k1,s0,s1,s2)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(reg_no,course) DO UPDATE SET
                    entries=excluded.entries,top2_rate=excluded.top2_rate,
                    avg_st=excluded.avg_st,avg_start_order=excluded.avg_start_order,
                    firsts=excluded.firsts,seconds=excluded.seconds,thirds=excluded.thirds,
                    fourths=excluded.fourths,fifths=excluded.fifths,sixths=excluded.sixths,
                    f_cnt=excluded.f_cnt,l0=excluded.l0,l1=excluded.l1,k0=excluded.k0,
                    k1=excluded.k1,s0=excluded.s0,s1=excluded.s1,s2=excluded.s2""",
                (r.reg_no, c.course, c.entries, c.top2_rate, c.avg_st, c.avg_start_order,
                 c.firsts, c.seconds, c.thirds, c.fourths, c.fifths, c.sixths,
                 c.f_cnt, c.l0, c.l1, c.k0, c.k1, c.s0, c.s1, c.s2),
            )
    conn.commit()
    return len(racers)
