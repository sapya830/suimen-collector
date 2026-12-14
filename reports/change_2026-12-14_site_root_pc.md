# 変更記録 2026-12-14 サイト整理（/pc をルートに、/pc 以外の画面を非表示）

- 依頼: saku（2026-12-14 11:49 JST）「/pc以外のサイトは非表示。影響が少なければ /pc を https://win-t50kedenbeh.tail3da332.ts.net（ルート）に」
- 状態: 作業ブランチ `claude/project-thread-dvywhf` で実装・localhost:8012 で確認 → 本番反映済み（2026-12-14 12:0x JST、master a9d073b ＋本記録）
- 承認者・承認日時: saku、2026-12-14 12:04 JST（プロジェクトチャット「サイト整理の本番反映を承認します」。/lab は残す案のまま）
- 収集・paper・モデル・購入ルールには触れていない

## 変更内容
| 対象 | 変更前 | 変更後 |
|---|---|---|
| `/` | 旧PC版 suimen-yomi.html | /pc と同じ画面（frontend/pc.html） |
| `/pc` | pc.html | 変更なし（ブックマーク・ホーム画面アプリ用に残す） |
| `/m` | スマホ旧版 m.html | `/` へ 302 転送 |
| `/m/sw.js` | /m 画面をキャッシュする SW | 自分を登録解除し /m 用キャッシュを消す SW |
| `/docs` `/redoc` `/openapi.json` | FastAPI 自動生成ページ | 404（出さない） |
| `/pc/manifest.webmanifest` | start_url `/pc` | start_url `/`（id `/pc` は据え置き＝入れ済みアプリは同じアプリのまま） |
| `/pc/sw.js` | キャッシュ `suimen-pc-v1`、対象 /pc /lab | `suimen-pc-v2`、対象 / /pc /lab |
| `frontend/lab.html` | 「レース画面へ」→ `/pc`、万舟率のレース行 → `/pc#race=` | → `/`、`/#race=`（戻る判定は / と /pc の両方） |
| `monitor/health_check.py` | `/m` の応答を確認 | `/` の応答を確認（項目名「/m画面」→「画面」） |
| `.claude/skills/claude-maint/maint_check.js` | /pc /lab /m を確認 | / /pc /lab を確認 |

- 変えないもの: /pc が使う API（`/m/board` `/m/race/*` `/m/series` `/m/ai_record` `/m/manshu_ai` `/m/hitrate` `/lab/api/preview` `/lab/api/second` など）、アイコン `/m/icon-*.png`、共通 `/notice.js` `/common.*`、旧 JSON API（/races 等）。
- `/lab` は /pc の「分析」ボタン（上部・下部）と選手名リンクの行き先なので残す（非表示にする場合は /pc の3か所のリンクも外す必要あり）。
- Tailscale serve は既に `/ → http://127.0.0.1:8000` なので設定変更なし。
- Discord 通知（run_alerts・health_check）にサイトURLは入っていない。

## 確認（localhost:8012、作業ツリーの API、本番DB読み取りのみ）
- `/` 200（pc.html と同サイズ）、`/pc` 200、`/lab` 200、`/m` 302→`/` 200、`/docs` `/redoc` `/openapi.json` 404
- `/m/board` `/m/ai_record` `/m/manshu_ai` `/m/hitrate` `/lab/api/meta` 200
- ブラウザで `/` を開きレース表示・コンソールエラーなし、選手名→/lab、/lab の「レース画面へ」が `/`

## 本番反映手順（承認後）
1. 本番の変更ファイルを `.bak_20261214r` で控える（api/server.py, api/mobile.py, frontend/lab.html, monitor/health_check.py, .claude/skills/claude-maint/maint_check.js）
2. master にマージ → `analysis/restart_api.sh` で API 再起動 → `/` `/pc` `/lab` `/m` の応答確認

## ロールバック
- タグ `site-before-rootpc-20261214`（= master 0045960）に該当5ファイルを戻すか `.bak_20261214r` を戻し、`analysis/restart_api.sh`。

## 本番反映結果（2026-12-14）
- `.bak_20261214r` を5ファイル分作成 → master に fast-forward（0045960→a9d073b）→ `analysis/restart_api.sh`
- 8000: `/` 200（/pc と同一内容）、`/pc` 200、`/lab` 200、`/m` 302→`/`、`/docs` `/redoc` `/openapi.json` 404、`/m/board` `/m/ai_record` `/m/manshu_ai` `/m/hitrate` `/lab/api/meta` 200
- Tailscale `https://win-t50kedenbeh.tail3da332.ts.net/` 200（/pc の画面）、`/m` 302→ルート
- 収集・paper・alerts のプロセス（3本）は再起動の前後で稼働したまま
