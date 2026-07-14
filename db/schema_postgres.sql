-- 水面読みコレクター: PostgreSQLスキーマ（本番用）
CREATE TABLE IF NOT EXISTS venue (
  jcd  INTEGER PRIMARY KEY,
  name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS race (
  id          BIGSERIAL PRIMARY KEY,
  race_date   DATE NOT NULL,
  jcd         INTEGER NOT NULL REFERENCES venue(jcd),
  race_no     INTEGER NOT NULL,
  grade_class TEXT,
  distance_m  INTEGER,
  pit_fixed   BOOLEAN DEFAULT FALSE,
  close_at    TEXT,
  UNIQUE (race_date, jcd, race_no)
);

CREATE TABLE IF NOT EXISTS program_entry (
  race_id    BIGINT NOT NULL REFERENCES race(id) ON DELETE CASCADE,
  lane       INTEGER NOT NULL,
  reg_no     INTEGER,
  name       TEXT,
  age        INTEGER,
  branch     TEXT,
  weight     INTEGER,
  grade      TEXT,
  nat_win    REAL, nat_top2 REAL,
  loc_win    REAL, loc_top2 REAL,
  motor_no   INTEGER, motor_top2 REAL,
  boat_no    INTEGER, boat_top2 REAL,
  hayami     INTEGER,
  PRIMARY KEY (race_id, lane)
);

CREATE TABLE IF NOT EXISTS race_condition (
  race_id      BIGINT PRIMARY KEY REFERENCES race(id) ON DELETE CASCADE,
  weather      TEXT,
  wind_dir     TEXT,
  wind_speed_m INTEGER,
  wave_cm      INTEGER
);

CREATE TABLE IF NOT EXISTS result (
  race_id      BIGINT NOT NULL REFERENCES race(id) ON DELETE CASCADE,
  lane         INTEGER NOT NULL,
  rank         TEXT,
  reg_no       INTEGER,
  name         TEXT,
  motor_no     INTEGER,
  boat_no      INTEGER,
  exhibition   REAL,
  entry_course INTEGER,
  start_timing TEXT,
  race_time    TEXT,
  PRIMARY KEY (race_id, lane)
);

CREATE TABLE IF NOT EXISTS odds_ts (
  id         BIGSERIAL PRIMARY KEY,
  race_id    BIGINT NOT NULL REFERENCES race(id) ON DELETE CASCADE,
  bet_type   TEXT NOT NULL,
  combo      TEXT NOT NULL,
  odds       REAL,
  fetched_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_odds_race_time ON odds_ts(race_id, fetched_at);
CREATE INDEX IF NOT EXISTS idx_odds_lookup ON odds_ts(race_id, bet_type, combo, fetched_at);

-- 払戻金(競走成績Kの[払戻金]サマリ由来): 100円あたりの確定払戻
CREATE TABLE IF NOT EXISTS payout (
  race_id  BIGINT NOT NULL REFERENCES race(id) ON DELETE CASCADE,
  bet_type TEXT NOT NULL,
  combo    TEXT,
  amount   INTEGER,
  PRIMARY KEY (race_id, bet_type)
);

-- 直前情報(締切前に先行取得): レース単位の水面気象
CREATE TABLE IF NOT EXISTS before_info (
  race_id       BIGINT PRIMARY KEY REFERENCES race(id) ON DELETE CASCADE,
  temp_c        REAL,
  weather       TEXT,
  wind_speed_m  INTEGER,
  wind_dir_code INTEGER,
  wind_dir      TEXT,
  water_temp_c  REAL,
  wave_cm       INTEGER,
  fetched_at    TIMESTAMPTZ
);

-- 直前情報: 艇単位の展示タイム・チルト・調整重量・展示進入/ST
CREATE TABLE IF NOT EXISTS before_entry (
  race_id     BIGINT NOT NULL REFERENCES race(id) ON DELETE CASCADE,
  lane        INTEGER NOT NULL,
  name        TEXT,
  exhibition  REAL,
  tilt        REAL,
  weight_kg   REAL,
  ex_course   INTEGER,
  ex_st       TEXT,
  PRIMARY KEY (race_id, lane)
);

-- レーサー期別成績マスタ（ファン手帳）
CREATE TABLE IF NOT EXISTS racer (
  reg_no       INTEGER PRIMARY KEY,
  name         TEXT, name_kana TEXT, branch TEXT, grade TEXT,
  birth_era    TEXT, birthdate TEXT, sex INTEGER, age INTEGER,
  height       INTEGER, weight INTEGER, blood_type TEXT,
  win_rate     REAL, top2_rate REAL,
  firsts       INTEGER, seconds INTEGER, starts INTEGER,
  final_cnt    INTEGER, champ_cnt INTEGER, avg_st REAL,
  prev_grade   TEXT, prev2_grade TEXT, prev3_grade TEXT,
  prev_index   REAL, cur_index REAL,
  period_year  INTEGER, period_no INTEGER,
  calc_from    TEXT, calc_to TEXT, training_period INTEGER,
  hometown     TEXT,
  no_course_l0 INTEGER, no_course_l1 INTEGER,
  no_course_k0 INTEGER, no_course_k1 INTEGER,
  fan_file     TEXT, updated_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS racer_course_stats (
  reg_no          INTEGER NOT NULL REFERENCES racer(reg_no) ON DELETE CASCADE,
  course          INTEGER NOT NULL,
  entries         INTEGER, top2_rate REAL, avg_st REAL, avg_start_order REAL,
  firsts INTEGER, seconds INTEGER, thirds INTEGER,
  fourths INTEGER, fifths INTEGER, sixths INTEGER,
  f_cnt INTEGER, l0 INTEGER, l1 INTEGER, k0 INTEGER, k1 INTEGER,
  s0 INTEGER, s1 INTEGER, s2 INTEGER,
  PRIMARY KEY (reg_no, course)
);
