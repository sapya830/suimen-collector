"""共通設定：レース場コード・公式URL・レート制限。"""
from __future__ import annotations

# 公式一括ダウンロード（LZH・固定長テキスト・CP932）
# B=番組表(出走前) / K=競走成績(結果)。いずれも 1日1ファイル。
LZH_BASE = "https://www1.mbrace.or.jp/od2"
LZH_B_URL = LZH_BASE + "/B/{yyyymm}/b{yymmdd}.lzh"  # 番組表
LZH_K_URL = LZH_BASE + "/K/{yyyymm}/k{yymmdd}.lzh"  # 競走成績

# リアルタイム層（スクレイピング）: 出走表/オッズ/直前情報
# jcd=場コード(2桁ゼロ埋め), rno=レース番号, hd=YYYYMMDD
OWPC = "https://www.boatrace.jp/owpc/pc/race"
RACELIST_URL = OWPC + "/racelist?rno={rno}&jcd={jcd}&hd={hd}"      # 出走表
BEFORE_URL   = OWPC + "/beforeinfo?rno={rno}&jcd={jcd}&hd={hd}"   # 直前情報(展示・進入・気象)
ODDS3T_URL   = OWPC + "/odds3t?rno={rno}&jcd={jcd}&hd={hd}"       # 3連単オッズ
ODDS3F_URL   = OWPC + "/odds3f?rno={rno}&jcd={jcd}&hd={hd}"       # 3連複
ODDS2TF_URL  = OWPC + "/odds2tf?rno={rno}&jcd={jcd}&hd={hd}"      # 2連単/2連複
ODDSK_URL    = OWPC + "/oddsk?rno={rno}&jcd={jcd}&hd={hd}"        # 拡連複
ODDSTF_URL   = OWPC + "/oddstf?rno={rno}&jcd={jcd}&hd={hd}"       # 単勝/複勝

# サーバ負荷を避けるための最小取得間隔（秒）。公式先例では3秒以上が推奨。
POLITE_INTERVAL_SEC = 3.0
USER_AGENT = "suimen-collector/0.1 (personal research; contact set in env)"

# 場コード → 場名
VENUES: dict[int, str] = {
    1: "桐生", 2: "戸田", 3: "江戸川", 4: "平和島", 5: "多摩川", 6: "浜名湖",
    7: "蒲郡", 8: "常滑", 9: "津", 10: "三国", 11: "びわこ", 12: "住之江",
    13: "尼崎", 14: "鳴門", 15: "丸亀", 16: "児島", 17: "宮島", 18: "徳山",
    19: "下関", 20: "若松", 21: "芦屋", 22: "福岡", 23: "唐津", 24: "大村",
}
