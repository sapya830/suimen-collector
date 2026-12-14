# 変更記録：UI第3段階レビューの指摘3点を /pc に反映

- 状態：**本番反映済み（2026-12-14 10:02 JST）**
- 承認：saku（2026-12-14 10:02 JST、プロジェクトチャット「見つかった3つの問題の修正と本番反映を承認します」）。実施：Claude
- 根拠：`reports/review_2026-12-14_ui_stage3.md`（指摘1〜3）
- 触れていないもの：収集（collector/）、paper、run_alerts.py、モデル（ml/models/**）、購入ルール、prod/

## 変更内容
| 指摘 | 内容 | ファイル |
|---|---|---|
| 1 高 | `/m/race` の出走表で boat_no が NULL か boat_top2>100 のとき boat_top2 を NULL（画面は「—」、緑字の対象外）。芦屋・福岡の出走表列ずれ対策 | api/mobile.py |
| 2 中 | オッズが使えない（古い・欠け、締切前）とき AI予想の「市場 1着」「妙味比」を「—」。見出しの「出しません」と揃える | frontend/pc.html（analyze） |
| 3 中 | 検証の注記「◎は市場より実際に近い」を、期間限定の表現と「3連単逆算は本命を低めに出す・◎を買うと得という意味ではない」に置換 | frontend/pc.html（verifyHTML） |

## 反映手順と確認
1. 控え：`api/mobile.py.bak_20261214r` `frontend/pc.html.bak_20261214r`（本番フォルダ）、Git タグ `site-before-reviewfix-20261214`（0c82a75）
2. master を 0c82a75 → 64f4c45 に早送り（ブランチ `claude/project-thread-ady31f`）
3. `analysis/restart_api.sh` で API 再起動（10:02 JST）
4. 確認：`/pc` `/lab` `/common.css` `/m/ai_record` が 200。`/m/race/1112599`（芦屋4R）の boat_top2 が全艇 null、`/m/race/1112623`（徳山4R）は従来値のまま。本番 /pc を 390px で表示し芦屋のボート2連が「—」、横はみ出し 0。配信 HTML に新注記あり。
5. 収集・paper・通知は止めていない（start.py・run_alerts・run_paper のプロセス継続、daily.log 10:02、paper.log 10:00）。

## 戻し方
- `git revert 64f4c45`（レビュー報告は残してよい）→ `bash analysis/restart_api.sh`
- または `.bak_20261214r` を元の名前に上書き → API 再起動
