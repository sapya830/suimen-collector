# features.py as-of 監査表（ドラフト）— 2026-12-12

前スレッドの監査表（`reports/review_response_2026-12-12.md` 指摘2(b)）の続き。今回足したのは「怪しい列を何で作り直せるか」と、前回「未検証」だった出走表の過去値の確認。

## 監査表
| 特徴量 | 出どころ | 発走時点で存在 | 今回の確認 | 作り直し |
|---|---|---|---|---|
| jcd, race_no, distance_m, pit_fixed | race | ○ | — | 不要 |
| grade, nat_win, loc_win, motor_top2 | program_entry | ○ | **アーカイブの出走表（brd_b3）と照合：1,944艇（2025-08-14, 11-28）で一致率 級別100%・全国勝率100%・当地勝率99.9%・モーター2連率99.9%** | 不要 |
| boat_top2 | program_entry | ○ | 一致率92.5%（ボート番号は一致。差の理由は未確認） | 不要（差は小さい） |
| nat_top2, loc_top2, age, prog_weight, hayami | program_entry | ○（推測） | nat_top2 は勝率との相関0.96で整合。brd_b3 の全国2連率は桁がずれていて照合に使えない（build_base は brd_l3 を使うので影響なし） | 不要 |
| water_ord, tide_ord, floodgate, river_flow | venue_characteristics | ○ | — | 不要 |
| **racer_win_rate, racer_top2_rate, racer_avg_st** | racer（2026後期の1期だけ、集計2025-11-01〜2026-04-30） | **×**（2026-05-15より前のレース） | — | **brd_ki で全期間作り直せる（下記）** |
| **course_top2_rate, course_avg_st, course_avg_start_order** | racer_course_stats（同じ1期） | **×**（同上） | — | **brd_ki の course1〜6 列で作り直せる** |
| excourse_*（post のみ） | racer_course_stats × 展示進入 | ×（同上） | — | 同上 |
| 展示・気象（post のみ） | before_entry / before_info | ○（展示後） | pre では未使用（assert_no_leakage） | 不要 |
| *_z, *_dmean, *_dbest, *_rank | 同じレースの6艇内 | 元の列に従う | — | 元の列を直せば直る |

## 作り直しの方法（提案、未実施）
- アーカイブ `brd_ki` には2026前期（集計2025-05-01〜10-31、1,625人）までの期別成績がある。suimen の racer（2026後期）と合わせると、suimen の全レース（program_entry は2025-07-13〜）に「そのレース時点で公開済みだった最新の期」を割り当てられる。今の `asof_racer=True` は NaN にするだけなので、値を入れられる分だけ情報が増える。
  - 例：2025-07-13〜2025-11-14 のレース → 2025後期（集計2024-11〜2025-04）、2025-11-15〜2026-05-14 → 2026前期（集計2025-05〜10）、以降 → 2026後期。
  - 公開日は「集計終了日＋15日」の仮定（前スレッドと同じ）。
- 出力は新しい派生DB `archive/features_racer_asof.db`（reg_no × 期の勝率・2連率・平均ST・コース別1〜6の2連率/平均ST/平均スタート順）。アーカイブは読み取りのみ、suimen.db は書き換えない。
- `build_features` に as-of 結合の分岐を足す（既定は今のまま）。本番と paper の出力は変えない。
- 次の期（2027前期、集計2026-05-01〜10-31）を取り込むと、2026-06〜10の検証月が直接漏れる。期ごとに残す作り（スキーマ変更）は、取り込み前に決める必要がある。

## 判断待ち
- 上の作り直しは優先2（12/15〜17）の作業。進めてよければ、その時点で派生DBを作り、wf_baseline を as-of 値で再走して step1/step2 の再現を見る。
