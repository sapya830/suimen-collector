"""レーサー期別成績（ファン手帳 fanYYMM.lzh）パーサ。

公式レイアウト（1レコード=416バイト固定長, CP932, CRLF区切り）に基づく。
出典: boatrace.jp/owpc/pc/extra/data/layout.html
配布: 前期=fanYY10, 後期=fanYY04（半年に1回更新）。

小数の扱い:
  勝率            /100 (0756→7.56)
  複勝率          /10  (0459→45.9%)
  平均ST          /100 (016→0.16)
  能力指数        /100 (7400→74.00)
  コース複勝率     /10
  コース平均ST     /100
  コース平均スタート順位 /100 (240→2.40)
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

REC_LEN = 416


def _s(b: bytes) -> str:
    return b.decode("cp932", "replace")


def _i(b: bytes):
    t = _s(b).strip()
    return int(t) if t.isdigit() else None


def _d(b: bytes, div: float):
    v = _i(b)
    return round(v / div, 2) if v is not None else None


@dataclass
class CourseStat:
    course: int
    entries: int | None       # 進入回数
    top2_rate: float | None   # 複勝率(%)
    avg_st: float | None      # 平均ST
    avg_start_order: float | None  # 平均スタート順位
    # 着別回数
    firsts: int | None = None
    seconds: int | None = None
    thirds: int | None = None
    fourths: int | None = None
    fifths: int | None = None
    sixths: int | None = None
    f_cnt: int | None = None      # F
    l0: int | None = None
    l1: int | None = None
    k0: int | None = None
    k1: int | None = None
    s0: int | None = None
    s1: int | None = None
    s2: int | None = None


@dataclass
class Racer:
    reg_no: int
    name: str
    name_kana: str
    branch: str
    grade: str
    birth_era: str
    birthdate: str            # YYMMDD(和暦)
    sex: int | None           # 1男 2女
    age: int | None
    height: int | None
    weight: int | None
    blood_type: str
    win_rate: float | None
    top2_rate: float | None
    firsts: int | None
    seconds: int | None
    starts: int | None
    final_cnt: int | None     # 優出回数
    champ_cnt: int | None     # 優勝回数
    avg_st: float | None
    prev_grade: str
    prev2_grade: str
    prev3_grade: str
    prev_index: float | None  # 前期能力指数
    cur_index: float | None   # 今期能力指数
    period_year: int | None
    period_no: int | None
    calc_from: str
    calc_to: str
    training_period: int | None  # 養成期
    hometown: str
    no_course_l0: int | None = None
    no_course_l1: int | None = None
    no_course_k0: int | None = None
    no_course_k1: int | None = None
    courses: list[CourseStat] = field(default_factory=list)


def parse_record(r: bytes) -> Racer:
    # --- 基本ブロック ---
    reg = _i(r[0:4])
    name = _s(r[4:20]).replace("\u3000", "").strip()
    kana = " ".join(_s(r[20:35]).split())
    branch = _s(r[35:39]).replace("\u3000", "").strip()
    grade = _s(r[39:41]).strip()
    era = _s(r[41:42]).strip()
    birth = _s(r[42:48]).strip()
    sex = _i(r[48:49])
    age = _i(r[49:51])
    height = _i(r[51:54])
    weight = _i(r[54:56])
    blood = _s(r[56:58]).strip()
    win_rate = _d(r[58:62], 100)
    top2 = _d(r[62:66], 10)
    firsts = _i(r[66:69])
    seconds = _i(r[69:72])
    starts = _i(r[72:75])
    final_cnt = _i(r[75:77])
    champ_cnt = _i(r[77:79])
    avg_st = _d(r[79:82], 100)

    # --- コース別サマリ(82〜160): 進入/複勝率/平均ST/平均スタート順位 ×6 ---
    course_summary = {}
    for c in range(1, 7):
        base = 82 + (c - 1) * 13
        course_summary[c] = dict(
            entries=_i(r[base:base + 3]),
            top2_rate=_d(r[base + 3:base + 7], 10),
            avg_st=_d(r[base + 7:base + 10], 100),
            avg_start_order=_d(r[base + 10:base + 13], 100),
        )

    # --- 級・指数・期間ブロック(160〜198) ---
    prev_grade = _s(r[160:162]).strip()
    prev2_grade = _s(r[162:164]).strip()
    prev3_grade = _s(r[164:166]).strip()
    prev_index = _d(r[166:170], 100)
    cur_index = _d(r[170:174], 100)
    period_year = _i(r[174:178])
    period_no = _i(r[178:179])
    calc_from = _s(r[179:187]).strip()
    calc_to = _s(r[187:195]).strip()
    training = _i(r[195:198])

    # --- コース別 着回数・失格ブロック(198〜402): 34バイト×6 ---
    courses = []
    for c in range(1, 7):
        base = 198 + (c - 1) * 34
        cnts = [_i(r[base + i * 3:base + i * 3 + 3]) for i in range(6)]  # 1〜6着
        b2 = base + 18
        cs = CourseStat(
            course=c,
            entries=course_summary[c]["entries"],
            top2_rate=course_summary[c]["top2_rate"],
            avg_st=course_summary[c]["avg_st"],
            avg_start_order=course_summary[c]["avg_start_order"],
            firsts=cnts[0], seconds=cnts[1], thirds=cnts[2],
            fourths=cnts[3], fifths=cnts[4], sixths=cnts[5],
            f_cnt=_i(r[b2:b2 + 2]), l0=_i(r[b2 + 2:b2 + 4]), l1=_i(r[b2 + 4:b2 + 6]),
            k0=_i(r[b2 + 6:b2 + 8]), k1=_i(r[b2 + 8:b2 + 10]),
            s0=_i(r[b2 + 10:b2 + 12]), s1=_i(r[b2 + 12:b2 + 14]), s2=_i(r[b2 + 14:b2 + 16]),
        )
        courses.append(cs)

    # --- コースなし失格・出身地(402〜416) ---
    no_l0 = _i(r[402:404]); no_l1 = _i(r[404:406])
    no_k0 = _i(r[406:408]); no_k1 = _i(r[408:410])
    hometown = _s(r[410:416]).replace("\u3000", "").strip()

    return Racer(
        reg_no=reg, name=name, name_kana=kana, branch=branch, grade=grade,
        birth_era=era, birthdate=birth, sex=sex, age=age, height=height,
        weight=weight, blood_type=blood, win_rate=win_rate, top2_rate=top2,
        firsts=firsts, seconds=seconds, starts=starts, final_cnt=final_cnt,
        champ_cnt=champ_cnt, avg_st=avg_st, prev_grade=prev_grade,
        prev2_grade=prev2_grade, prev3_grade=prev3_grade, prev_index=prev_index,
        cur_index=cur_index, period_year=period_year, period_no=period_no,
        calc_from=calc_from, calc_to=calc_to, training_period=training,
        hometown=hometown, no_course_l0=no_l0, no_course_l1=no_l1,
        no_course_k0=no_k0, no_course_k1=no_k1, courses=courses,
    )


def parse_fan_bytes(raw: bytes) -> list[Racer]:
    records = [ln for ln in raw.split(b"\r\n") if len(ln) == REC_LEN]
    return [parse_record(r) for r in records]


if __name__ == "__main__":
    import sys, json
    with open(sys.argv[1], "rb") as f:
        racers = parse_fan_bytes(f.read())
    print(f"racers={len(racers)}")
    print(json.dumps(asdict(racers[0]), ensure_ascii=False, indent=2))
