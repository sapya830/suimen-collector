"""会場特性（水質・潮の影響）の参照データ投入。

出典: 複数の競艇情報サイトの記述を突合(2026年時点)。
  - 水質(海水/淡水/汽水): kyoutei-navi.com の24場一覧表
  - 潮の影響の大小: 同サイトの「潮の影響が小さい海水/汽水場」リスト
    (浜名湖・蒲郡・常滑・津・下関・大村は水門等により影響小)
  - 江戸川は一級河川(中川)を100%利用する唯一の場で、潮+川の流れの
    ダブル影響を受ける難水面(Wikipedia「競艇場」、boat-know.com等で一致)
  - 徳山は「潮の影響が特に大きい」場として複数サイトで言及

注意: これはファン向け解説記事の突合であり公式の学術データではない。
モデルに組み込む前に、K(確定成績)の実データで統計的に検証すること。
"""
from __future__ import annotations

# jcd: (water_type, tide_impact, floodgate, river_flow, notes)
VENUE_CHARACTERISTICS: dict[int, tuple[str, str, bool, bool, str]] = {
    1:  ("淡水", "なし", False, False, "阿佐美沼の淡水を利用"),
    2:  ("淡水", "なし", False, False, "戸田漕艇場の水面。全国最狭幅の水面"),
    3:  ("汽水", "大",   False, True,  "一級河川(中川)を100%利用する唯一の場。潮流+川の流れの二重影響で全国屈指の難水面"),
    4:  ("海水", "大",   False, False, "東京湾とつながる。満潮時に1マークにうねり発生、干潮時はダッシュ有利"),
    5:  ("淡水", "なし", False, False, "砂利採取場跡地。周囲を防風林に囲まれ「日本一の静水面」"),
    6:  ("汽水", "小",   True,  False, "浜名湖の汽水。水域が広く潮の影響は比較的小さい"),
    7:  ("汽水", "小",   True,  False, "三河湾と水門でつながる。塩分濃度は低く淡水に近い走りやすい水面"),
    8:  ("海水", "小",   True,  False, "伊勢湾に面するが水門で仕切られ干満差はほぼなし。海からの向かい風が強い"),
    9:  ("汽水", "小",   True,  False, "プール型水面に伊勢湾の海水が流れ込む形。潮の影響は限定的"),
    10: ("淡水", "なし", False, False, "人工プール型。周囲を丘に囲まれ年間を通じ追い風"),
    11: ("淡水", "なし", False, False, "琵琶湖の淡水。日本一の水面積、春〜夏は沖からの風で荒れることがある"),
    12: ("淡水", "なし", False, False, "人工プール型(コンクリート護岸)。工業用水のため水が硬い"),
    13: ("淡水", "なし", False, False, "湿地帯を利用した人工プール型。多摩川と並ぶ静水面"),
    14: ("海水", "大",   False, False, "瀬戸内海に直結。潮位差の影響が大きく、風向きにより季節傾向が定説と逆転する場として知られる"),
    15: ("海水", "大",   False, False, "瀬戸内海に直結。2マーク後方から潮の出入りがあり、満潮時は追い潮"),
    16: ("海水", "大",   False, False, "瀬戸内海に直結"),
    17: ("海水", "大",   False, False, "瀬戸内海に直結"),
    18: ("海水", "大",   False, False, "瀬戸内海に直結。潮の影響が特に大きい場のひとつとされる"),
    19: ("海水", "小",   True,  False, "水門等の影響で潮位差は比較的小さいとされる"),
    20: ("海水", "大",   False, False, "洞海湾とつながる。水面状況が変わりやすい場のひとつ"),
    21: ("淡水", "なし", False, False, "人工プール型。1マークバック側の葦の群生が消波装置代わり"),
    22: ("汽水", "大",   False, True,  "那珂川と博多湾がぶつかる位置。満潮時に1マーク付近で海水と淡水が衝突しうねりが発生、24場随一の判定難易度"),
    23: ("淡水", "なし", False, False, "松浦川の淡水を利用。年間を通じ追い風が多くスピード優先のレース展開"),
    24: ("海水", "小",   True,  False, "大村湾とつながるが水門等で影響は比較的小さい。満潮時は2マーク付近にうねり発生も、全条件下でインが強い水面"),
}


def seed_venue_characteristics(conn) -> int:
    """venue_characteristics テーブルへ投入(冪等)。"""
    rows = [(jcd, *vals) for jcd, vals in VENUE_CHARACTERISTICS.items()]
    conn.executemany(
        """INSERT INTO venue_characteristics(jcd,water_type,tide_impact,floodgate,river_flow,notes)
           VALUES(?,?,?,?,?,?)
           ON CONFLICT(jcd) DO UPDATE SET
            water_type=excluded.water_type, tide_impact=excluded.tide_impact,
            floodgate=excluded.floodgate, river_flow=excluded.river_flow,
            notes=excluded.notes""",
        rows,
    )
    conn.commit()
    return len(rows)


if __name__ == "__main__":
    from .db import connect, init_db
    c = connect()
    init_db(c)
    n = seed_venue_characteristics(c)
    print(f"venue_characteristics: {n}場を投入")
