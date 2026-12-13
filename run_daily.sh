#!/bin/bash
# 開催日の自動起動: 収集(start.py) + 注目レースアラート(run_alerts --loop) を併走。
# scheduler が全レース確定後に終了したら、アラートも止めて終了する。
cd /mnt/c/Users/saqya/suimen-collector || exit 1

echo "=== daily start: $(date) ===" > daily.log
# 前日〜3日前の競走成績(K)を取り直す（ナイター場のKは当日の巡回終了後に公開されるため漏れる。2026-12-10追加）
for n in 1 2 3; do
  d=$(date -d "-$n day" +%F)
  timeout 120 ./.venv/bin/python3 run_batch.py "$d" K >> daily.log 2>&1
  sleep 5
done
# 収集: B/K取込 → 締切連動オッズ収集
NO_API=1 ./.venv/bin/python3 start.py >> daily.log 2>&1 &   # API は run_api.sh が24時間動かす(2026-12-10)
COL=$!

sleep 45   # B/K取込と scheduler の起動を待つ

# 注目レースアラート: 締切30分前以内を巡回し Discord 通知（webhookは alert_config.json）
./.venv/bin/python3 -u run_alerts.py --loop --lead 30 --stage pre >> alerts.log 2>&1 &
AL=$!

# 候補ルールの前向き記録（購入なし）: 締切60秒前のオッズで判断→paper_decisions/paper_bets
./.venv/bin/python3 run_paper.py --loop >> paper.log 2>&1 &
PA=$!

# COMBO-Q8 Phase 0 の前向き記録（購入・買い目なし。板の時刻と固定モデルの予測だけ保存。2026-12-15 から。封印 reports/prereg_combo_q8_2026-12-13.md）
./.venv/bin/python3 -u run_paper_combo_q8.py --loop >> paper_combo_q8.log 2>&1 &
CQ=$!

echo "collector=$COL alert=$AL paper=$PA combo_q8=$CQ" >> daily.log
wait $COL                 # 収集が終わったら
kill $AL 2>/dev/null      # アラート巡回も停止
./.venv/bin/python3 run_paper.py --summary >> paper.log 2>&1   # 最終突合
kill $PA 2>/dev/null
kill $CQ 2>/dev/null
echo "=== daily done: $(date) ===" >> daily.log
