"""番組表(B)ファイルのパーサ。

構造:
  STARTB
  {JCD}BBGN
    <場ヘッダ数行>
    　NＲ  <クラス>  H<距離>m  電話投票締切予定<HH:MM>
    ---
    <ヘッダ2行>
    ---
    <艇1..6の固定行>
    ...(12R分)
  {JCD}BEND
  ...(場の数だけ)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict

from .util import z2h, to_float, to_int, clean_name

VENUE_BGN = re.compile(r"^(\d{2})BBGN")
VENUE_END = re.compile(r"^(\d{2})BEND")

# 　１Ｒ  予選　　　　          Ｈ１８００ｍ  電話投票締切予定１７：４１
# 　７Ｒ  予選　　　　 進入固定 Ｈ１８００ｍ ... のように距離前に語句が挟まる場合あり
RACE_HEAD = re.compile(
    r"^\s*([0-9０-９]{1,2})[RＲ]\s+(.+?)[HＨ]([0-9０-９]{3,4})[mｍ].*?"
    r"([0-9０-９]{1,2}[:：][0-9０-９]{2})"
)

# 1 3850小川知行54群馬55B1 4.41 24.73 3.93 13.33 75 20.00 72 33.33              6
ENTRY = re.compile(
    r"^([1-6])\s+(\d{4})(\D+?)(\d{2})(\D+?)(\d{2})([AB][12])\s+(.+)$"
)


@dataclass
class BEntry:
    lane: int              # 艇番
    reg_no: int            # 登録番号
    name: str              # 選手名
    age: int | None
    branch: str            # 支部
    weight: int | None
    grade: str             # 級別 A1/A2/B1/B2
    nat_win: float | None  # 全国勝率
    nat_top2: float | None # 全国2連率
    loc_win: float | None  # 当地勝率
    loc_top2: float | None # 当地2連率
    motor_no: int | None
    motor_top2: float | None
    boat_no: int | None
    boat_top2: float | None
    hayami: int | None     # 早見


@dataclass
class BRace:
    race_no: int
    grade_class: str       # 予選/一般/準優 等
    distance_m: int | None
    close_at: str | None   # HH:MM
    pit_fixed: bool = False # 進入固定
    entries: list[BEntry] = field(default_factory=list)


@dataclass
class BVenue:
    jcd: int
    races: list[BRace] = field(default_factory=list)


# 数値8列（全国勝率,全国2率,当地勝率,当地2率,ﾓｰﾀｰNo,ﾓｰﾀｰ2率,ﾎﾞｰﾄNo,ﾎﾞｰﾄ2率）。
# 固定幅のため3桁の No は直前の2率と空白なしで続く（例 "26.24165 33.97" = ﾓｰﾀｰ2率26.24・ﾎﾞｰﾄNo165・ﾎﾞｰﾄ2率33.97）。
# 率は必ず小数2桁なので、空白に頼らず小数2桁で区切る。2026-12-14（芦屋・福岡で 2025-07 以降ずれていた）
_NUMS = re.compile(
    r"^\s*(\d+\.\d{2})\s*(\d+\.\d{2})\s*(\d+\.\d{2})\s*(\d+\.\d{2})"
    r"\s*(\d{1,3})\s*(\d+\.\d{2})\s*(\d{1,3})\s*(\d+\.\d{2})(.*)$"
)


def _parse_entry(line: str) -> BEntry | None:
    m = ENTRY.match(line)
    if not m:
        return None
    lane, reg, name, age, branch, weight, grade, tail = m.groups()
    toks = tail.split()
    mn = _NUMS.match(z2h(tail))
    if mn:
        nums = list(mn.groups()[:8])
    else:  # 想定外の形は従来どおり空白で分ける
        nums = toks[:8] + [None] * (8 - len(toks[:8]))
    # 早見は行末の固定2桁（1行79バイト、今節成績は65〜76バイト目、早見は77〜78バイト目）。
    # 旧コードは最後のトークンを取っていたため、早見が空欄だと今節成績（例 12211）を早見にしていた。
    # 名前以降は半角なので、行末2文字＝行末2バイト。2026-12-14 承認 saku
    if len(line.encode("cp932", errors="replace")) >= 78:
        hayami = line[-2:].strip() or None
    else:  # 行末が切られた行は早見なしとみなす
        hayami = None
    return BEntry(
        lane=int(lane), reg_no=int(reg), name=clean_name(name),
        age=to_int(age), branch=clean_name(branch), weight=to_int(weight),
        grade=grade,
        nat_win=to_float(nums[0]), nat_top2=to_float(nums[1]),
        loc_win=to_float(nums[2]), loc_top2=to_float(nums[3]),
        motor_no=to_int(nums[4]), motor_top2=to_float(nums[5]),
        boat_no=to_int(nums[6]), boat_top2=to_float(nums[7]),
        hayami=to_int(hayami),
    )


def parse_b_lines(lines: list[str]) -> list[BVenue]:
    venues: list[BVenue] = []
    cur_v: BVenue | None = None
    cur_r: BRace | None = None
    for line in lines:
        mb = VENUE_BGN.match(line)
        if mb:
            cur_v = BVenue(jcd=int(mb.group(1)))
            venues.append(cur_v)
            cur_r = None
            continue
        if VENUE_END.match(line):
            cur_v = None
            cur_r = None
            continue
        if cur_v is None:
            continue
        mh = RACE_HEAD.match(line)
        if mh:
            rno, gclass, dist, close = mh.groups()
            gclass = gclass.replace("\u3000", "").strip()
            pit_fixed = "進入固定" in gclass
            gclass = gclass.replace("進入固定", "").strip()
            cur_r = BRace(
                race_no=int(z2h(rno)),
                grade_class=gclass,
                distance_m=to_int(dist),
                close_at=z2h(close).replace("：", ":"),
                pit_fixed=pit_fixed,
            )
            cur_v.races.append(cur_r)
            continue
        if cur_r is not None:
            e = _parse_entry(line)
            if e:
                cur_r.entries.append(e)
    return venues


def parse_b_bytes(raw: bytes) -> list[BVenue]:
    from .util import decode_cp932
    return parse_b_lines(decode_cp932(raw))


if __name__ == "__main__":
    import sys, json
    with open(sys.argv[1], "rb") as f:
        vs = parse_b_bytes(f.read())
    print(f"venues={len(vs)}")
    v = vs[0]
    print(f"jcd={v.jcd} races={len(v.races)}")
    r = v.races[0]
    print(json.dumps(asdict(r), ensure_ascii=False, indent=2))
