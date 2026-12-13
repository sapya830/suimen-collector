# 分析ページ /lab の追加（2026-12-10 20時、依頼: saku）

## 目的
/pc（レース直前に使う画面）とは別に、過去データから戦略を考える人向けの分析ページを用意する。購入機能・買い指示はなし。

## 変更
- 新規 analysis/lab/build_lab.py: suimen.db（2024-01〜）と data/manshu.db（グレード・開催区分・種別）を読み、data/lab.db を作り直す（月ごとに読込、約1.5〜5分）。
  races（1レース1行）、entries（1艇1行）、racers（選手検索用）。既存DBは読むだけ。
- 新規 analysis/lab/run_build_lab.sh（手動実行用）。analysis/opendata/run_daily_fill.sh の最後（万舟率の後）に組み込み、毎朝6:30に更新。
- 新規 api/lab.py（/lab と /lab/api/*）、api/server.py に include_router を追加。起動時に既定条件の集計を先に作る。
- 新規 frontend/lab.html: タブ4つ（概況・コース／条件で比べる／出目と配当／選手）と共通の絞り込み（期間・場・グレード・種別・開催・風速・波高・R・進入）。
  条件はURLの#に入るので、共有・再読み込みでも同じ画面。スマホ幅は表を横スクロール。
- /pc のヘッダに「分析」ボタン。

## 確認
- 全期間 16.3万レース・96.9万艇。既定（直近1年）55,401R、1コース1着率55.5%、万舟率16.3%。
- 応答: 既定条件0.1秒未満（事前集計）、条件変更時1〜5秒（初回）、選手検索0.1秒。
- 戸田×風7m以上（85R）で1コース1着率40.0%などフィルタ動作を確認。375px幅で横はみ出しなし。

## ロールバック
- api/server.py.bak_20261210lab に戻す（/lab が消える）。analysis/opendata/run_daily_fill.sh.bak_20261210lab に戻す。frontend/pc.html.bak_20261210lablink。
- data/lab.db・api/lab.py・frontend/lab.html・analysis/lab/ は削除してよい（他から参照なし）。
