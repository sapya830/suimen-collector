# 変更記録（案）2026-12-13 サイトのコードレビュー指摘7件への対応

- 状態：**作業ブランチ `claude/review-fixes-1213` で実装・localhost 確認済み。本番（master・稼働中API）には未反映。反映は saku の承認後。**
- 依頼：saku（2026-12-13、司令塔経由。方針・優先順位を承認。/m の回収率表示開始は300点、古い板は締切前で5分超）
- 実施：Claude
- 収集（collector/）・paper（ml/paper_*.py、run_paper.py）・モデル・購入ルールには触れていない。

## 変更内容
| # | 指摘 | 対応 | ファイル |
|---|---|---|---|
| 1 | 認証なし＋0.0.0.0＋CORS全許可、副作用のあるGET | uvicorn を `127.0.0.1` で待受（`SUIMEN_API_HOST` で変更可）。CORS は既定で無効（`SUIMEN_CORS_ORIGINS` に書いたオリジンだけ許可）。`/races/{id}/suimen` と `/forecast/summary` は **GET＝読むだけ／POST＝取得・突合あり**に分け、POST は `X-Suimen: 1` ヘッダ必須（別サイトからの送信を弾く）。画面の実レース読込と成績表示は POST に変更 | api/server.py, ml/forecast.py, run_api.sh, start.py, start.sh, analysis/run_api.sh, analysis/restart_api.sh, frontend/index.html, suimen-yomi.html |
| 2 | PC画面バックテストに結果リーク | `/suimen` の展示タイム・進入・気象を確定成績で補完するのをやめた（直前情報のみ、無ければ展示なし・枠なり）。応答から結果列（res_*）も外した。選手成績・コース別成績・逃げ回数は「今の値」なので、画面と応答（asof_note）に「未来情報を含む参考値」と明記 | api/server.py, frontend/index.html, suimen-yomi.html |
| 3 | /m の途中回収率 | 本日の3連単paperは点数のみ（回収率を削除）。単勝paperは精算300点未満のルールは回収率・収支・最大DDを API から返さず「—」表示 | api/mobile.py, frontend/m.html |
| 4 | predict.py の NaN 埋めが無警告 | 欠けた列を `missing_features`・`degraded` として返し、/、/pc、/m に「精度低下」を表示。予測値そのものは変えていない（paper・通知の動きは同じ） | ml/predict.py, 各画面 |
| 5 | オッズ板の鮮度・完備性 | 3連単の最新板が「締切前で取得から5分超」または「120点未満」なら EV を出さない（/m・/pc は EV 空欄、/ は期待値計算にオッズを使わない）。理由を画面に表示 | api/common.py（新規）, api/mobile.py, api/server.py, 各画面 |
| 6 | 入力検証 | stage は pre/post のみ（他は422）、days 1〜365、/m/race の top 1〜120、tide の不正な at は400 | api/server.py, api/mobile.py |
| 7 | mobile.py の例外握りつぶし・busy_timeout | テーブル未作成だけ「データなし」、それ以外の DB エラーはログに残して500。API の接続は全部 busy_timeout 5秒（DB は WAL 運用を確認済み） | api/common.py, api/mobile.py, api/server.py |

## localhost での確認（worktree の API を 127.0.0.1:8011 で起動、本番DBを参照）
- Windows から 127.0.0.1:8011 は 200、WSL の外向きアドレス（172.24.x）からは接続拒否。現行本番（0.0.0.0:8000）は同じアドレスから 200 が返る＝今は WSL 外向きに開いている。
- 別オリジン（Origin: http://evil.example）への CORS ヘッダは返らない。
- POST にヘッダなし → 403（/suimen・/forecast/summary とも）。ヘッダありの POST と GET → 200。
- stage=bad → 422、days=9999 → 422、top=999 → 422、days=0 → 422、tide at=xx → 400。
- 12/12 のレース：応答の進入は直前情報のみ（結果の値は入らない）、気象は before 由来。
- 12/13 の締切前レース15件：取得19〜269秒前の板は EV あり、**締切7.6分前で329秒前の板は「板が古い」で EV 空欄**、未取得は「オッズ未取得」。締切後は判定しない。
- /m/paper_win（90日）：XPOOL 467点は回収率あり、L1W3 38点は回収率・収支なし。
- predict：degraded=False、missing_features=[]（現行モデルで欠け列なし）。
- 画面 /、/pc、/m を開いてコンソールエラーなし（/lab の 500/503 は worktree に data/lab.db 等が無いためで、本番 8000 では同じ URL が 200）。/ の画面内からの POST も 200。
- `node --check`：/、suimen-yomi.html（バンドル内）、/pc、/m のインラインスクリプトすべて構文OK。

## 本番反映の手順（承認後）
1. `git merge claude/review-fixes-1213`（master）。変更ファイルの `.bak_20261213review` を先に作る。
2. API の再起動：`run_api.sh` は bash が実行中に読み直すので、**ループごと止めて起動し直す**（`pkill -f run_api.sh; pkill -f 'uvicorn api.server:app --host'` の後、SuimenApi タスクが10分以内に起動。すぐ戻すなら suimen_api.ps1 を手動実行）。収集（start.py の scheduler）は止まらない（NO_API=1 運用）。
3. 確認：`tailscale serve` 経由（https）で /pc・/m・/ が開けること、/ で実レース読込ができること。

## 気をつける点
- 締切10〜30分前は3連単の取得が5分おきなので、取得直前の数十秒は「板が古い」になり EV が消える時間帯がある（基準どおりの動き）。
- 別端末・別ポートから / の API 欄に別オリジンを入れて使っていた場合は、`SUIMEN_CORS_ORIGINS` の設定が要る。
- `/m/series`（開催日程の外部取得とキャッシュファイル書き込み）は GET のまま。DB には書かない。

## ロールバック
- `git revert <merge commit>` または各 `.bak_20261213review` を戻し、API を再起動。

## 本番反映（2026-12-13）
- 承認：saku（14:51 JST ごろ、司令塔経由）。実施：Claude。
- 14:52 JST：対象13ファイルを `.bak_20261213review` に控え、run_api.sh ループと uvicorn を停止、master を b5cc499 に fast-forward、suimen_api.ps1 で再起動（14:52:34）。
- 確認：待受 `127.0.0.1:8000`（`ss -ltn`）。WSL 外向きアドレスからは接続拒否。/・/pc・/m は localhost と Tailscale（https）の両方で 200、画面のコンソールエラーなし、/ からの POST は 200、ヘッダなし POST は 403。
- 収集（collector.scheduler、08:01 起動）・run_paper・run_alerts は止めておらず、反映後もログが進んでいる（daily.log 14:53:17、paper.log 14:53:04）。
