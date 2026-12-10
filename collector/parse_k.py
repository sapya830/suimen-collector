"""競走成績(K)ファイルのパーサ。

構造:
  STARTK
  {JCD}KBGN
    <場ヘッダ + [払戻金]サマリ>
    NR  <クラス>  H<距離>m  <天候>  風 <風向> <風速>m  波 <波高>cm
    <ヘッダ2行>
    ---
    <着 艇 登番 選手名 ﾓｰﾀｰ ﾎﾞｰﾄ 展示 進入 ST ﾚｰｽﾀｲﾑ> x6
    <単勝/複勝/2連単/2連複/拡連複/3連単/3連複 の払戻ブロック>
  {JCD}KEND
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict

from .util import to_float, to_int, clean_name, z2h

VENUE_BGN = re.compile(r"^(\d{2})KBGN")
VENUE_END = re.compile(r"^(\d{2})KEND")

#    1R       予選　　　　                 H1800m  雨　  風  東　　 1m  波　  1cm
RACE_HEAD = re.compile(
    r"^\s*(\d{1,2})R\s+(.+?)H(\d{3,4})m\s+(\S+?)\s+風\s+(\S+?)\s+(\d+)m\s+波\s+(\d+)cm"
)

# [払戻金] サマリ行: " 1R  1-3-2  550  1-2-3  250  1-3  190  1-3  190"
# 列は 3連単 / 3連複 / 2連単 / 2連複 の順。各列は「組番 金額」または「不成立」。
PAYOUT_HEAD = re.compile(r"\[払戻金\]")
PAYOUT_ROW = re.compile(r"^\s*(\d{1,2})R\s+(.+?)\s*$")
# 3連単/3連複=「a-b-c 金額」、2連単/2連複=「a-b 金額」、不成立は組番なし
_PAY_TRI = re.compile(r"^([1-6]-[1-6]-[1-6])\s+(\d+)")
_PAY_DUO = re.compile(r"^([1-6]-[1-6])\s+(\d+)")
# 払戻金列の型: 3連単,3連複,2連単,2連複
_PAY_TYPES = ("3t", "3f", "2t", "2f")

#   01  4 3353 前　田　　光　昭 35   57  7.03   5    0.21     1.53.7
RESULT = re.compile(
    r"^\s*(\d{2}|F|L|K0|S0)\s+([1-6])\s+(\d{4})\s+(\S.*?\S)\s+(\d+)\s+(\d+)\s+"
    r"([\d.]+)\s+([1-6])\s+([F0-9][\d.]*)\s*(.*)$"
)


def _norm_time(s: str | None) -> str | None:
    if not s:
        return None
    s = s.strip()
    # 着外・失格は ".  ." 等 → 無効
    if s in ("", ".", ".  .", ". .") or set(s) <= {".", " "}:
        return None
    return s


# 決まり手(1着行の末尾に付く)。長い語を先に判定（まくり差し→まくり）。
_KIMARITE = ("まくり差し", "まくり", "逃げ", "差し", "抜き", "恵まれ")
_RACE_TIME_RE = re.compile(r"\d+\.\d+\.\d+")


def _split_time_kimarite(rest: str | None) -> tuple[str | None, str | None]:
    """結果行末尾(レースタイム＋任意の決まり手)を (race_time, kimarite) に分離。

    決まり手は1着行にのみ付く。無ければ (time, None)。着外(F/L)等は (None, None)。
    """
    rest = (rest or "").strip()
    if not rest:
        return None, None
    kim = next((k for k in _KIMARITE if k in rest), None)
    m = _RACE_TIME_RE.search(rest)
    return (m.group() if m else None), kim


@dataclass
class KResult:
    rank: str            # 着(01..06 / F / L 等)
    lane: int            # 艇番
    reg_no: int
    name: str
    motor_no: int | None
    boat_no: int | None
    exhibition: float | None  # 展示タイム
    entry_course: int | None  # 進入コース
    start_timing: str | None  # ST(Fなら'F.xx')
    race_time: str | None     # レースタイム
    kimarite: str | None = None  # 決まり手(1着のみ)


@dataclass
class KRace:
    race_no: int
    grade_class: str
    distance_m: int | None
    pit_fixed: bool
    weather: str | None
    wind_dir: str | None
    wind_speed_m: int | None
    wave_cm: int | None
    kimarite: str | None = None   # 決まり手(レース単位: ヘッダ行末尾)。1着に紐づく。
    results: list[KResult] = field(default_factory=list)


@dataclass
class KVenue:
    jcd: int
    races: list[KRace] = field(default_factory=list)
    # race_no -> {bet_type: (combo|None, amount|None)}
    payouts: dict[int, dict[str, tuple[str | None, int | None]]] = field(default_factory=dict)


def _parse_payout_body(body: str) -> dict[str, tuple[str | None, int | None]]:
    """[払戻金]行の本文を 3連単/3連複/2連単/2連複 の順に読む。

    各列は「組番 金額」。不成立・特払など組番の無い列は1トークンとして
    読み飛ばし (None, None) を記録する。
    """
    toks = body.split()
    out: dict[str, tuple[str | None, int | None]] = {}
    i = 0
    for col, bt in enumerate(_PAY_TYPES):
        if i >= len(toks):
            break
        tok = toks[i]
        parts = tok.split("-")
        need = 3 if col < 2 else 2
        is_combo = (len(parts) == need and all(p in "123456" for p in parts))
        if is_combo and i + 1 < len(toks) and toks[i + 1].isdigit():
            out[bt] = (tok, int(toks[i + 1]))
            i += 2
        else:
            # 不成立 / 特払 等（組番なし）。1トークン消費して欠損扱い
            out[bt] = (None, None)
            i += 1
    return out


def _parse_result(line: str) -> KResult | None:
    m = RESULT.match(line)
    if not m:
        return None
    rank, lane, reg, name, motor, boat, exhib, course, st, rest = m.groups()
    rtime, kim = _split_time_kimarite(rest)
    return KResult(
        rank=rank, lane=int(lane), reg_no=int(reg), name=clean_name(name),
        motor_no=to_int(motor), boat_no=to_int(boat),
        exhibition=to_float(exhib), entry_course=to_int(course),
        start_timing=(st or "").strip() or None,
        race_time=_norm_time(rtime),
        kimarite=kim,
    )


def parse_k_lines(lines: list[str]) -> list[KVenue]:
    venues: list[KVenue] = []
    cur_v: KVenue | None = None
    cur_r: KRace | None = None
    in_payout = False
    for line in lines:
        mb = VENUE_BGN.match(line)
        if mb:
            cur_v = KVenue(jcd=int(mb.group(1)))
            venues.append(cur_v)
            cur_r = None
            in_payout = False
            continue
        if VENUE_END.match(line):
            cur_v = None
            cur_r = None
            in_payout = False
            continue
        if cur_v is None:
            continue
        # [払戻金] サマリ表の取り込み
        if PAYOUT_HEAD.search(line):
            in_payout = True
            continue
        if in_payout:
            mp = PAYOUT_ROW.match(line)
            body = mp.group(2) if mp else ""
            # 組番か不成立で始まる行だけを払戻行とみなす。
            # それ以外(空行・レース見出し等)が来たらサマリ表は終了。
            if mp and (_PAY_TRI.match(body) or body.startswith("不成立")):
                cur_v.payouts[int(mp.group(1))] = _parse_payout_body(body)
                continue
            in_payout = False
        mh = RACE_HEAD.match(line)
        if mh:
            rno, gclass, dist, weather, wdir, wspd, wave = mh.groups()
            gclass = gclass.replace("\u3000", "").strip()
            pit_fixed = "進入固定" in gclass
            gclass = gclass.replace("進入固定", "").strip()
            cur_r = KRace(
                race_no=int(rno),
                grade_class=gclass,
                distance_m=to_int(dist),
                pit_fixed=pit_fixed,
                weather=weather.replace("\u3000", "").strip() or None,
                wind_dir=wdir.replace("\u3000", "").strip() or None,
                wind_speed_m=to_int(wspd), wave_cm=to_int(wave),
            )
            cur_v.races.append(cur_r)
            continue
        # レースのヘッダ2行目(列見出し)の末尾に決まり手が付く: "... ﾚｰｽﾀｲﾑ 逃げ"
        if cur_r is not None and cur_r.kimarite is None \
           and "ﾚｰｽﾀｲﾑ" in line and "登番" in line:
            tail = line.split("ﾚｰｽﾀｲﾑ", 1)[1].replace("　", " ").strip()
            cur_r.kimarite = next((k for k in _KIMARITE if k in tail), None)
            continue
        if cur_r is not None and len(cur_r.results) < 6:
            res = _parse_result(line)
            if res:
                cur_r.results.append(res)
    return venues


def parse_k_bytes(raw: bytes) -> list[KVenue]:
    from .util import decode_cp932
    return parse_k_lines(decode_cp932(raw))


if __name__ == "__main__":
    import sys, json
    with open(sys.argv[1], "rb") as f:
        vs = parse_k_bytes(f.read())
    print(f"venues={len(vs)}")
    v = vs[0]
    print(f"jcd={v.jcd} races={len(v.races)}")
    print(json.dumps(asdict(v.races[0]), ensure_ascii=False, indent=2))
