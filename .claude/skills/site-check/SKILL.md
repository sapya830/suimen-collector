---
name: site-check
description: 画面（/pc 基準、/lab）の改修前後の確認手順。frontend/pc.html や api/mobile.py・api/lab.py を変えたとき、画面の表示確認を頼まれたときに使う。
---

# 画面の確認（/pc・/lab）

## 改修のきまり
- 新規・改修は `frontend/pc.html`（素の HTML）と `api/mobile.py`。/lab は `frontend/lab.html` + `api/lab.py`。`/m` と `/`（suimen-yomi.html）には新機能を足さない。
- 編集前に `<file>.bak_YYYYMMDD<印>` を作る。

## 確認
1. API が上がっているか: `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/pc` が 200。`/lab` も同様。
2. `api/*.py` を変えたら `bash analysis/restart_api.sh`（API だけ再起動。収集は止まらない）→ 数秒後に 1 を再確認。
3. 表示は組み込みブラウザ（または Playwright）で `/pc` を開き、コンソールエラーが無いこと、主要パネルに数値が出ていることを見る。
4. 旧版 `suimen-yomi.html` を触った場合のみ: バンドラ出力の JSON をデコード→パッチ→再エンコード、`</script` を `<\/script` にエスケープ、`node --check` で構文確認、同じパッチを `frontend/index.html` にも。

## 報告
- 正常なら「/pc 200、/lab 200、コンソールエラーなし」の1行。崩れがあればスクリーンショットを添える。
