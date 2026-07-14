# 水面読みコレクター

競艇データをリアルタイムに収集・蓄積するシステム（ボーターズ相当のデータ基盤）。
公式の確定データ（バッチ）と、締切まで変動するオッズ・直前情報（リアルタイム）を
二層で収集し、DBに蓄積して API で配信する。既存の予想ツール「水面読み」から叩ける。

## データソース

| 層 | 内容 | 取得元 | 更新頻度 |
|----|------|--------|----------|
| バッチ | 番組表(B) 出走表・選手成績・締切時刻・進入固定 | `www1.mbrace.or.jp/od2/B/…` (LZH/固定長/CP932) | 1日1回 |
| バッチ | 競走成績(K) 着順・展示・進入・ST・気象・払戻 | `www1.mbrace.or.jp/od2/K/…` (LZH/固定長/CP932) | 1日1回 |
| マスタ | レーサー期別成績(ファン手帳) 選手profile・勝率・コース別成績 | `boatrace.jp/…/kibetsu/fanYYMM.lzh` (LZH/固定長/CP932) | 半年に1回 |
| リアルタイム | オッズ 全7券種(3連単/3連複/2連単/2連複/拡連複/単勝/複勝) | 公式レースページ `owpc/pc/race/odds*` | 締切接近で高頻度 |
| リアルタイム | 直前情報(展示T・チルト・調整重量・展示進入/ST・水面気象) | 公式レースページ `owpc/pc/race/beforeinfo` | 展示航走後〜締切前 |

公式の「番組表閲覧／オッズ情報・結果／競走成績閲覧」の閲覧系サービスは2025-03-05に終了。
確定系は上記LZHダウンロードが引き続き利用可能。**利用規約と robots.txt を必ず確認すること。**

## アーキテクチャ

```
[バッチワーカー] run_batch.py ─┐
   download → decompress(lha) → parse(B/K) → ingest
                                ├─▶ [DB] SQLite/PostgreSQL ─▶ [API] FastAPI ─▶ 水面読み/フロント
[リアルタイムワーカー] scheduler ┘
   締切連動で snapshot_race → odds_ts(時系列)
```

## セットアップ

```bash
sudo apt-get install -y lhasa          # LZH解凍コマンド
pip install -r requirements.txt
```

## 一発起動

セットアップ（venv・依存）→当日データ取込→API＋締切連動収集を、1コマンドで起動します。

```bash
./start.sh                 # 当日ぶん。venvが無ければ自動作成・依存導入
./start.sh 2026-07-05      # 日付指定
PORT=9000 ./start.sh       # ポート変更(既定8000)
NO_SCHEDULER=1 ./start.sh  # API配信のみ(収集ループなし)
SKIP_INGEST=1 ./start.sh   # 取込を飛ばして即起動
```

bashが無い/Windowsなら Python版（依存導入済みの前提）:
```bash
python start.py            # 引数・環境変数は start.sh と同じ
```

起動後、表示されるURL（LAN内IPも表示）を水面読みの連携カードに入れれば繋がります。Ctrl+C でAPI・スケジューラをまとめて停止します。個別に動かしたい場合は下記の各コマンドを使ってください。

## 使い方

### バッチ（確定データ）
```bash
python run_batch.py 2026-07-05            # B・K両方
python run_batch.py 2026-07-05 K          # 競走成績のみ
python run_batch.py 2026-07-01 2026-07-05 # 期間一括
```
冪等（同じ日を再取得しても重複しない）。cron例：
```
30 23 * * *  cd /path && python run_batch.py $(date -d yesterday +\%F) K
```

### レーサーマスタ（ファン手帳・期別成績）
半年に1回更新。最新の存在する期を自動選択して `racer` / `racer_course_stats` に取込。
```bash
python run_fan.py            # 最新期を自動取得
python run_fan.py fan2604    # 期を指定
```
公式レイアウト(416バイト固定長)準拠。選手profile・勝率・複勝率・平均ST・能力指数に加え、
コース別（進入回数・複勝率・平均ST・平均スタート順位・着別回数・失格数）を保持。
cron例（毎月1日に最新を確認）：`0 6 1 * *  cd /path && python run_fan.py`

### リアルタイム（オッズ時系列）
締切連動でオッズを取得・蓄積。まず当日のBを投入して締切時刻を入れておく。
```bash
python run_batch.py $(date +%F) B         # 当日の締切時刻を取り込み
python -m collector.scheduler $(date +%F) # 締切連動ポーリング開始
python -m collector.scheduler $(date +%F) --once  # 1巡だけ(検証)
```
取得間隔（既定）：T-30〜10分=5分、T-10〜3分=2分、T-3〜0分=30秒、締切後=確定1回。
直前情報(展示・進入・気象)は締切T-15分以内で一度だけ先行取得する（`BEFORE_WINDOW_MIN`）。

オッズは全7券種を収集（`DEFAULT_BET_TYPES`）。`bet_type` コード:
`3t`=3連単, `3f`=3連複, `2t`=2連単, `2f`=2連複, `k`=拡連複, `win`=単勝, `place`=複勝。
2連単/2連複は同一ページ、単勝/複勝も同一ページなので、`snapshot_race` はページ単位で
1回だけ取得する（重複DLなし）。拡連複・複勝は範囲オッズ 'min-max' のため下限を数値保存。

単発で直前情報だけ取得する例:
```python
from collector.db import connect, init_db
from collector.realtime import snapshot_before
c = connect(); init_db(c)
rid = c.execute("SELECT id FROM race WHERE race_date=? AND jcd=? AND race_no=?",
                ("2026-07-05", 24, 1)).fetchone()[0]
snapshot_before(c, rid, jcd=24, rno=1, hd="20260705")
```

### API
```bash
uvicorn api.server:app --reload
# GET /races?date=2026-07-05&jcd=24
# GET /races/{race_id}                    番組表(選手マスタ・枠なりコース成績を紐付け)+結果+気象+直前情報
# GET /races/{race_id}/before             直前情報(展示T・チルト・展示進入/ST・水面気象)
# GET /races/{race_id}/odds?bet_type=3t   オッズ時系列(最新+推移)。bet_type=3t/3f/2t/2f/k/win/place
# GET /racers/{reg_no}                     選手期別成績+コース別成績(1〜6コース)
```

## DBスキーマ（要点）

- `race` … 日付×場×レースの一意キー。`close_at`(締切)・`pit_fixed`(進入固定) を保持
- `program_entry` … 出走前の選手別成績（全国/当地 勝率・2連率、モーター/ボート）
- `result` / `race_condition` … 着順・展示・進入・ST／天候・風向・風速・波
- `before_info` / `before_entry` … 直前情報。締切前に先行取得する水面気象と、艇別の
  展示タイム・チルト・調整重量・展示進入コース・展示ST（フライングは `F.xx`）
- `racer` / `racer_course_stats` … レーサー期別成績マスタ（ファン手帳）。選手profile・
  勝率・複勝率・能力指数・養成期＋コース別（進入/複勝率/平均ST/平均スタート順位/着別回数/失格）
- `odds_ts` … `(race_id, bet_type, combo, odds, fetched_at)` の**時系列**。締切までの推移を保存

SQLite（`db/schema_sqlite.sql`）で開発、本番は `db/schema_postgres.sql` を利用し
`collector/db.py` の接続部を psycopg に差し替え（SQLは概ね共通）。

## 実装上の要点・注意

- **文字コード**：固定長テキストは CP932。全角/半角混在でバイト位置がずれやすい
- **ヘッダ異形**：`進入固定` 等が距離の手前に挟まる行がある（パーサは吸収済み）
- **5艇レース**：欠場で5艇のレースが実在する（結果が5件でも正常）
- **礼儀**：`POLITE_INTERVAL_SEC`(既定3秒)以上の間隔・User-Agent明示。並列度を上げすぎない
- **オッズ組番復元**：公式表の `is-boatColorN` クラス/セル艇番と列位置・rowspanから組番を
  復元（位置依存が少ない）。公式のHTML変更で崩れ得るので、券種ごとの期待件数
  （3連単120・3連複20・2連単30・2連複15・拡連複15・単勝6・複勝6）で検知する運用を推奨

## 拡張の指針

- Postgres移行後、`odds_ts` を時系列DB的に集約（締切T-nでのオッズ断面ビュー等）
- 拡連複・複勝の範囲オッズは現状下限のみ保存。上限も要るなら列追加 or 別テーブル化
- ファン手帳は「算出期間」の固定成績。番組表(B)の全国勝率は適用期が異なり得るため一致しない
  ことがある（仕様通り）。用途に応じてどちらを使うか選ぶこと
- 風向コード(`is-windN`)→方位マップ(`parse_before.WIND_DIR`)は暫定。厳密な方位定義は
  公式の矢印表現に合わせて検証・調整すること
