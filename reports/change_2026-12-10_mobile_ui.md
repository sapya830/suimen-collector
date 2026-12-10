# 変更記録: スマホ用画面 /m の試作（2026-12-10）

- 依頼: saku（プロジェクトスレッド経由、UI試作）
- 実施: Claude、2026-12-10 08:20〜08:50 JST
- 性質: 表示のみ。モデル・ルール・閾値・購入ルール・DBは変更なし。購入機能なし。

## 変更内容
- 新規 `api/mobile.py`: `/m`（画面）, `/m/board`, `/m/signals`, `/m/race/{id}`, `/m/paper_win`（読み取りのみ）
- `api/server.py`: 上記 router を include（3行）
- 新規 `frontend/m.html`: スマホ画面（締切順／妙味／記録対象(paper該当)／単勝paper／マイ買い目＝マークシート記入順。レース詳細で出走表・AI1着確率・AI3連単候補・フォーメーション選択）。マイ買い目は端末の localStorage のみ
- `frontend/index.html` と `suimen-yomi.html`（template をデコード→パッチ→再エンコード、`</script` は `</script`）: autoFetchResults / loadForecast の既定APIを `location.origin`（http/https時）に変更

## 反映
- 稼働中の uvicorn(:8000) は再起動まで /m を持たない。次回 `start.py` 起動から有効。

## ロールバック
- `api/server.py.bak_20261210m`, `frontend/index.html.bak_m`, `suimen-yomi.html.bak_m` を戻し、`api/mobile.py` と `frontend/m.html` を削除

---
# 追記: 気になった点の改善（2026-12-10 09:00頃 JST、依頼: saku）

## 1. hayami 型エラー
- 原因: 番組表の「早見」が1レース6艇とも NULL だと pandas が object 型にし、LightGBM が拒否。12/10は芦屋の12R全部が該当（12/6にも1R）。alerts.log に同エラー41件。
- 修正 `ml/features.py`: DB由来の数値列が object 型なら `pd.to_numeric` で数値(NaN)にそろえる。値は変えない。通常レース(1087900)の予測値が修正前と完全一致することを確認。
- 影響: 再起動後、alerts と paper/paper_f（同じ build_features を使用）がこれらのレースでも判断できるようになる（これまでは error で対象外）。ルール・閾値・モデルは不変。
- バックアップ: `ml/features.py.bak_20261210h`

## 2. レース詳細の初回約20秒
- 内訳: lightgbm/sklearn の import 約8秒（初回のみ）＋会場別決まり手集計SQL 約4秒（毎回）。
- 修正 `ml/kimarite.py`: `venue_kimarite_rates` をプロセス内で1時間キャッシュ（全期間集計なので値はほぼ変わらない）。
- 修正 `api/mobile.py`: API起動時に裏スレッドでモデル読込と当日開催場の決まり手集計を済ませる。
- 結果(8001で検証): 起動後の待ちが終わるとレース詳細は約0.15秒（修正前: 初回約20秒・以降約4秒）。起動直後の1〜2分は準備中のため遅いことがある。
- バックアップ: `ml/kimarite.py.bak_20261210h`, `api/mobile.py.bak_20261210h`

## ロールバック（追記分）
- 上記 .bak_20261210h を戻す。

---
# 追記2: おすすめ買い・期待値買い・予算買い（2026-12-10 11時頃 JST、依頼: saku）

- 変更 `frontend/m.html` のみ（バックアップ `frontend/m.html.bak_20261210buy`）。表示と端末内保存だけ。購入処理・本番ルールなし。
- AIのおすすめ買い: AI確率順に合計確率40%まで・最大6点（画面で変更可）。合計的中確率と合成オッズを表示。
- 期待値買い: AI確率×最新オッズ≥1.2、AI確率≥2%、オッズ<30（画面で変更可）。60秒前オッズWFの回収率0.62〜0.69の注意書きを常時表示。
- 予算買い: 予算（既定1,000円）を、おすすめ／期待値／自分の目に100円単位で配分。払戻均等（既定）／均等／確率比例。トリガミは赤表示。
- マイ買い目: 金額つき保存に対応。同じ目は1行に合算（マークシート1目1行）。
- 修正: フォーメーション選択ボタンの2〜6号艇の数字が見えなかった（CSSの上書き）。
- ロールバック: `frontend/m.html.bak_20261210buy` を戻す。

---
# 追記3: ホーム画面に追加（PWA）（2026-12-10 11:50頃 JST、依頼: saku）
- `api/mobile.py`: `/m/manifest.webmanifest`（名前「水面読み」、全画面表示、start_url /m）, `/m/sw.js`（/m の画面だけネット優先でキャッシュ、APIデータはキャッシュしない）, `/m/icon-192.png` `/m/icon-512.png`
- `frontend/m.html`: manifest・アイコンのリンク、Service Worker 登録（失敗しても画面は動く）
- 新規 `frontend/m-icon-192.png` `m-icon-512.png`（`analysis/make_m_icons.py` で生成）
- 確認: 各URLが正しい型で200。sw.js は構文OK。アプリ内ブラウザは Service Worker 非対応のため登録は未確認（スマホの Chrome で確認が必要）
- バックアップ: `api/mobile.py.bak_20261210pwa`, `frontend/m.html.bak_20261210pwa`
