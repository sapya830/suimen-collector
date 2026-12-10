-- 水面読みコレクター: SQLiteスキーマ（ローカル開発用）
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS venue (
  jcd  INTEGER PRIMARY KEY,
  name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS race (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  race_date   TEXT NOT NULL,          -- YYYY-MM-DD
  jcd         INTEGER NOT NULL,
  race_no     INTEGER NOT NULL,
  grade_class TEXT,                   -- 予選/一般/準優/優勝 等
  distance_m  INTEGER,
  pit_fixed   INTEGER DEFAULT 0,      -- 進入固定
  close_at    TEXT,                   -- HH:MM(番組表の締切予定)
  UNIQUE (race_date, jcd, race_no)
);

-- 番組表(出走前)：選手ごとの成績
CREATE TABLE IF NOT EXISTS program_entry (
  race_id    INTEGER NOT NULL REFERENCES race(id) ON DELETE CASCADE,
  lane       INTEGER NOT NULL,        -- 艇番 1..6
  reg_no     INTEGER,
  name       TEXT,
  age        INTEGER,
  branch     TEXT,
  weight     INTEGER,
  grade      TEXT,                    -- A1/A2/B1/B2
  nat_win    REAL, nat_top2 REAL,     -- 全国 勝率/2連率
  loc_win    REAL, loc_top2 REAL,     -- 当地 勝率/2連率
  motor_no   INTEGER, motor_top2 REAL,
  boat_no    INTEGER, boat_top2 REAL,
  hayami     INTEGER,
  PRIMARY KEY (race_id, lane)
);

-- 競走成績(結果)：水面気象
CREATE TABLE IF NOT EXISTS race_condition (
  race_id      INTEGER PRIMARY KEY REFERENCES race(id) ON DELETE CASCADE,
  weather      TEXT,
  wind_dir     TEXT,
  wind_speed_m INTEGER,
  wave_cm      INTEGER
);

-- 競走成績(結果)：着順・展示・進入・ST
CREATE TABLE IF NOT EXISTS result (
  race_id      INTEGER NOT NULL REFERENCES race(id) ON DELETE CASCADE,
  lane         INTEGER NOT NULL,
  rank         TEXT,                  -- 01..06 / F / L 等
  reg_no       INTEGER,
  name         TEXT,
  motor_no     INTEGER,
  boat_no      INTEGER,
  exhibition   REAL,                  -- 展示タイム
  entry_course INTEGER,               -- 進入コース
  start_timing TEXT,                  -- ST
  race_time    TEXT,
  kimarite     TEXT,                  -- 決まり手(1着のみ: 逃げ/差し/まくり/まくり差し/抜き/恵まれ)
  PRIMARY KEY (race_id, lane)
);

-- リアルタイム：オッズ時系列（締切まで刻々更新）
CREATE TABLE IF NOT EXISTS odds_ts (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  race_id    INTEGER NOT NULL REFERENCES race(id) ON DELETE CASCADE,
  bet_type   TEXT NOT NULL,           -- 3t/3f/2t/2f/win/place
  combo      TEXT NOT NULL,           -- '1-2-3' 等
  odds       REAL,
  fetched_at TEXT NOT NULL            -- ISO8601
);
CREATE INDEX IF NOT EXISTS idx_odds_race_time ON odds_ts(race_id, fetched_at);
CREATE INDEX IF NOT EXISTS idx_odds_lookup ON odds_ts(race_id, bet_type, combo, fetched_at);

-- 払戻金(競走成績Kの[払戻金]サマリ由来): 100円あたりの確定払戻
CREATE TABLE IF NOT EXISTS payout (
  race_id  INTEGER NOT NULL REFERENCES race(id) ON DELETE CASCADE,
  bet_type TEXT NOT NULL,            -- 3t/3f/2t/2f
  combo    TEXT,                     -- '1-2-3' 等(不成立時はNULL)
  amount   INTEGER,                  -- 100円あたり払戻金(円, 不成立時はNULL)
  PRIMARY KEY (race_id, bet_type)
);

-- 直前情報(締切前に先行取得): レース単位の水面気象
CREATE TABLE IF NOT EXISTS before_info (
  race_id       INTEGER PRIMARY KEY REFERENCES race(id) ON DELETE CASCADE,
  temp_c        REAL,
  weather       TEXT,
  wind_speed_m  INTEGER,
  wind_dir_code INTEGER,
  wind_dir      TEXT,
  water_temp_c  REAL,
  wave_cm       INTEGER,
  fetched_at    TEXT
);

-- 直前情報: 艇単位の展示タイム・チルト・調整重量・展示進入/ST
CREATE TABLE IF NOT EXISTS before_entry (
  race_id     INTEGER NOT NULL REFERENCES race(id) ON DELETE CASCADE,
  lane        INTEGER NOT NULL,
  name        TEXT,
  exhibition  REAL,      -- 展示タイム
  tilt        REAL,      -- チルト
  weight_kg   REAL,      -- 調整重量
  ex_course   INTEGER,   -- 展示進入コース
  ex_st       TEXT,      -- 展示ST(F/L含む)
  PRIMARY KEY (race_id, lane)
);

-- レーサー期別成績マスタ（ファン手帳）
CREATE TABLE IF NOT EXISTS racer (
  reg_no       INTEGER PRIMARY KEY,
  name         TEXT,
  name_kana    TEXT,
  branch       TEXT,       -- 支部
  grade        TEXT,       -- 級別
  birth_era    TEXT, birthdate TEXT, sex INTEGER, age INTEGER,
  height       INTEGER, weight INTEGER, blood_type TEXT,
  win_rate     REAL,       -- 勝率
  top2_rate    REAL,       -- 複勝率(2連率,%)
  firsts       INTEGER, seconds INTEGER, starts INTEGER,
  final_cnt    INTEGER,    -- 優出回数
  champ_cnt    INTEGER,    -- 優勝回数
  avg_st       REAL,
  prev_grade   TEXT, prev2_grade TEXT, prev3_grade TEXT,
  prev_index   REAL, cur_index REAL,      -- 能力指数
  period_year  INTEGER, period_no INTEGER, -- 集計期
  calc_from    TEXT, calc_to TEXT,
  training_period INTEGER, -- 養成期
  hometown     TEXT,       -- 出身地
  no_course_l0 INTEGER, no_course_l1 INTEGER,
  no_course_k0 INTEGER, no_course_k1 INTEGER,
  fan_file     TEXT,       -- 取込元(fanYYMM)
  updated_at   TEXT
);

-- レーサー コース別成績（1〜6コース）
CREATE TABLE IF NOT EXISTS racer_course_stats (
  reg_no          INTEGER NOT NULL REFERENCES racer(reg_no) ON DELETE CASCADE,
  course          INTEGER NOT NULL,   -- 1..6
  entries         INTEGER,            -- 進入回数
  top2_rate       REAL,               -- コース複勝率(%)
  avg_st          REAL,               -- コース平均ST
  avg_start_order REAL,               -- 平均スタート順位
  firsts INTEGER, seconds INTEGER, thirds INTEGER,
  fourths INTEGER, fifths INTEGER, sixths INTEGER,
  f_cnt INTEGER, l0 INTEGER, l1 INTEGER, k0 INTEGER, k1 INTEGER,
  s0 INTEGER, s1 INTEGER, s2 INTEGER,
  PRIMARY KEY (reg_no, course)
);
