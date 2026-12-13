# 変更記録 2026-12-13 UI刷新 第1段階（見た目の土台）

- 状態：**本番反映済み（2026-12-13 21:59 JST、saku 承認 21:58）。**
- 依頼：saku（2026-12-13、司令塔経由。根拠：boatrace-site-boaters-gap / boatrace-site-ui-audit 2026-12-13）
- 実施：Claude
- 触れていないもの：収集（collector/）、paper（ml/paper_*.py・run_paper.py）、モデル、購入ルール、API の中身（/m/race などの数値）。表示規律（300点未満は回収率・収支・DDを「—」、日次回収率なし、古い板で EV 非表示、TMQ-150 は表示しない）はそのまま。購入・投票の導線は無い。
- 参考サイトのロゴ・文章・画像・固有の演出は使っていない（配色・部品はオリジナル）。

## 現行版のバックアップと復元手順
- Git タグ：`site-before-redesign-20261213`（master 72b532c、GitHub にもプッシュ済み）
- ファイル控え（本番フォルダ）：`frontend/m.html` `frontend/pc.html` `frontend/lab.html` `frontend/notice.js` `api/mobile.py` `api/lab.py` の `.bak_20261213ui`
- 復元（どちらか）：
  1. `git checkout site-before-redesign-20261213 -- frontend/m.html frontend/pc.html frontend/lab.html api/mobile.py` → `git commit` → API 再起動（`bash analysis/restart_api.sh`。画面ファイルだけなら再起動不要で、ブラウザの再読み込みで戻る）
  2. `.bak_20261213ui` を元の名前に上書きコピー（同上）
  - `frontend/common.css` `frontend/common.js` は新規なので、残っていても旧画面には影響しない。

## 変更内容
| 項目 | 内容 | ファイル |
|---|---|---|
| 共通化 | `frontend/common.css`（トークン＋部品）と `frontend/common.js`（`SX.state` 状態表示、`SX.skeleton` スケルトン、`SX.fail` 再試行つきエラー、整形関数）を新設し、`/common.css` `/common.js` で配信。3画面は自分の `<style>` の後に読み込む | frontend/common.*, api/mobile.py（配信ルート2本） |
| デザイントークン | 3画面で別々だった本文色・補助色・罫線・成功/警告/失敗・艇番色・フォントを1組に統一（旧変数名 `--acc` `--navy` `--good` なども同じ値へ寄せる）。pc/lab の直書き色（#cbd5e1 #c9d1db #9aa5b1 #e3e8ef）を変数に置換。薄字は白地4.5:1以上に | common.css, pc.html, lab.html |
| 濃紺＋金 | ヘッダーを深い濃紺のグラデーション＋下端に金の細線。ロゴ横に金の菱形マーク。カード見出しに金の縦線、選択中のタブ・セグメントに金のライン、キーボード操作時の輪郭も金 | common.css, 各 h1 |
| 部品の型 | ボタン（主＝紺地／副＝白地＋罫線／小）、ピル・バッジ、カード（角丸10px＋薄い影）、艇番バッジ（m の .ln と pc/lab の .l を同じ色に） | common.css |
| 状態表示の格付け | 情報＝青、注意＝黄、異常＝赤。**古い板は黄の「注意」**（以前は赤字）、AI の特徴量欠け・取得失敗は赤の「異常」。/pc のヘッダーも「オッズ待ち」の黄タグに | m.html, pc.html, common.* |
| スケルトン＋再試行 | 「読み込み中…」の文字をカード型のスケルトンに。取得失敗には「再試行」ボタン（/m 一覧・レース・万舟率・単勝paper、/pc レース、/lab） | m.html, pc.html, lab.html |
| タップ領域・フォーカス | ボタン・セグメント・タブ・レース/場ボタンを最低36px（小ボタン32px）。`:focus-visible` に金の輪郭 | common.css |
| 横スクロールの手がかり | 横にはみ出すカードの左右端に影 | common.css |

## localhost での確認（worktree の API を 127.0.0.1:8011、本番 DB を読み取り）
- `/common.css` `/common.js` `/m` `/pc` `/lab` `/lab/api/meta` すべて 200。インラインスクリプトと common.js は `node --check` で構文OK。
- 変更前（本番 8000）と変更後（8011）を同じ時刻・同じ幅でヘッドレス Chrome で撮影：`reports/ui_stage1_2026-12-13/`
  - `before_/after_m_list.png`（スマホ一覧）、`before_/after_m_race.png`（スマホのレース詳細）、`before_/after_pc.png`（PC 1440px）、`before_/after_lab.png`（分析 1280px）、`after_states.png`（状態表示とスケルトンの見本）
- 表示の数値・並び・規律（単勝paper の「—」など）は変わらないことを画面で確認。

## 本番反映の手順（承認後）
1. master にマージ（画面ファイル4つ＋新規2つ＋api/mobile.py）。
2. API 再起動（`api/mobile.py` に配信ルートを足したため）：`bash analysis/restart_api.sh`（run_api.sh が数秒で起動し直す。収集・paper は止まらない）。
3. /m・/pc・/lab をスマホ（Tailscale）と PC で開いて確認。PWA を入れている場合は一度再読み込み。

## 本番反映（2026-12-13 21:59 JST）
- 承認：saku（2026-12-13 21:58 JST、司令塔経由）
- master を `claude/ui-stage1`（bfd495d）へ早送り。バックアップ（タグ `site-before-redesign-20261213`、`.bak_20261213ui`）は残したまま。
- `analysis/restart_api.sh` で uvicorn を停止 → run_api.sh（pid 4363、14:52 起動のまま）が 21:59:28 に起動し直し（127.0.0.1:8000 で待受）。
- 確認：localhost と Tailscale の両方で `/` `/pc` `/m` `/lab` `/common.css` が 200。/pc と /m が common.css・common.js を読み込んでいる。
- 収集（start.py）と注目通知（run_alerts.py）は動作継続。paper（run_paper.py --loop）は当日の全レース突合を終えて 21:15 に通常終了済み（毎日の動作どおり）。
- 別件（反映前に発生、反映とは無関係）：16:01:41〜16:21:39 JST に収集が約20分止まり、SuimenWatchdog が 16:20 に run_daily.sh を再起動して復旧。daily.log は再起動で上書きされ原因は未特定。12/13 の pre2tf 比較（変更前の基準日）はこの20分ぶん件数が少ない。
