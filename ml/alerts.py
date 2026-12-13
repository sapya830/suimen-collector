"""注目レース検知＋Discord通知。

3つの信号を、学習済みモデル(/predict相当)＋締切直近オッズ板から計算する:
  1) 妙味/乖離(EV)    … モデル確率×オッズが高い目（AIと市場の評価が離れた目）
  2) 大荒れ予感        … 本命不在(最有力艇でも1着率が低い)＋風などの荒れ条件
  3) 本命高信頼×高オッズ … 本命の1着確率は高いのにオッズが潰れていない

■ 正直な位置づけ（身内公開でも明記推奨）
  これは「注目レースの検知・情報配信」であって“必勝の合図”ではない。
  先の検証で乖離(EV)狙いはROI約0.80＝黒字化しない。荒れ検知も変動予告であり
  的中保証ではない。鳴った目を機械的に買えば勝てる、ではない点を必ず添える。

Discord通知は Webhook URL に JSON を POST するだけ（追加依存なし）。
URL は環境変数 DISCORD_WEBHOOK_URL か引数で渡す（コードに書かない・commitしない）。
"""
from __future__ import annotations

import json
import urllib.request

import numpy as np

from ml.predict import predict_win_probs
from ml.trifecta import trifecta_probs
from ml.ev import latest_odds_board

DISCLAIMER = "※注目レースの通知です。買えば勝てる合図ではありません。"
# 2026-12-11 案A（承認: saku）: 妙味/乖離・本命妙味は既定で止める（過去2か月の1点買いで回収率65%前後）。
# 大荒れ予感は残し、paperルール該当レースの通知は run_alerts.py の _paper_notify で送る。


def compute_signals(conn, race_id: int, stage: str = "pre", models_dir: str = "ml/models",
                    ev_min: float = 3.0, ev_min_prob: float = 0.08,
                    arashi_max_fav: float = 0.30,
                    honmei_p1: float = 0.60, honmei_ev: float = 1.5, myomi: bool = False) -> dict | None:
    """1レースの3信号を計算。発火した信号のリストを返す。モデル/6艇不成立は None。"""
    wp = predict_win_probs(conn, race_id, stage, models_dir)
    if wp is None:
        return None
    p = wp.sort_values("lane")["p"].to_numpy()
    combos, tri = trifecta_probs(p)
    prob_map = dict(zip(combos, tri))
    odds = latest_odds_board(conn, race_id)
    max_win = float(p.max())
    fav = int(p.argmax()) + 1
    signals = []

    # 1) 妙味/乖離(EV): モデルが一定以上(ev_min_prob)評価した目に限り EV=確率×オッズ 最大。
    #    確率下限が無いと「極小確率×巨大オッズ」の穴目で名目EVが常に高くなりノイズになる。
    if myomi and odds:
        evs = [(c, prob_map[c], odds[c], prob_map[c] * odds[c])
               for c in combos if c in odds and prob_map[c] >= ev_min_prob]
        if evs:
            c, pr, od, ev = max(evs, key=lambda x: x[3])
            if ev >= ev_min:
                signals.append({
                    "type": "妙味/乖離", "combo": c, "prob": pr, "odds": od, "ev": ev,
                    "msg": f"妙味候補 {c} ＝ AI{pr*100:.0f}%(市場より高評価) × {od:.1f}倍 = EV{ev:.2f}"})

    # 2) 大荒れ予感: 本命不在(最有力でも低い) or 風3m以上×本命弱め
    wrow = conn.execute(
        "SELECT wind_speed_m FROM before_info WHERE race_id=?", (race_id,)).fetchone()
    wind = wrow[0] if wrow and wrow[0] is not None else None
    if max_win <= arashi_max_fav or (wind is not None and wind >= 3 and max_win <= 0.5):
        signals.append({
            "type": "大荒れ予感", "max_win": max_win, "fav": fav, "wind": wind,
            "msg": f"大荒れ予感：本命不在（最有力{fav}号艇でも{max_win*100:.0f}%）"
                   + (f" ／ 風{wind}m" if wind else "")})

    # 3) 本命高信頼×高オッズ: 本命確率高い＋モデル本線の3連単に配当が残る
    if myomi and odds:
        ti = int(np.argmax(tri))
        tc, tp, to = combos[ti], float(tri[ti]), odds.get(combos[ti])
        if to and max_win >= honmei_p1 and tp * to >= honmei_ev:
            signals.append({
                "type": "本命妙味", "combo": tc, "prob": tp, "odds": to, "p1": max_win,
                "msg": f"本命高信頼×好配当：本命{fav}号艇{max_win*100:.0f}% ／ "
                       f"本線 {tc} {to:.1f}倍(EV{tp*to:.2f})"})

    return {"race_id": race_id, "fav": fav, "max_win": max_win, "signals": signals}


def build_discord_payload(race_meta: dict, result: dict) -> dict:
    """Discord embed ペイロードを作る。race_meta: {venue,rno,close_at,...}。"""
    color = {"妙味/乖離": 0x2ecc71, "大荒れ予感": 0xe74c3c, "本命妙味": 0x3498db, "paper該当": 0x9b59b6}
    types = [s["type"] for s in result["signals"]]
    head = f"🚨 {race_meta.get('venue','?')} {race_meta.get('rno','?')}R"
    if race_meta.get("close_at"):
        head += f"（締切 {race_meta['close_at']}）"
    fields = [{"name": s["type"], "value": s["msg"], "inline": False}
              for s in result["signals"]]
    embed = {
        "title": head,
        "description": "／".join(types),
        "color": color.get(types[0], 0x95a5a6) if types else 0x95a5a6,
        "fields": fields,
        "footer": {"text": DISCLAIMER},
    }
    return {"embeds": [embed]}


def send_discord(webhook_url: str, payload: dict, dry_run: bool = False):
    """Discord Webhook に POST。dry_run=True なら送らずペイロードを返す。

    Discord は User-Agent 無し(Python-urllib)を403で弾くため明示。
    旧ドメイン discordapp.com は discord.com へ正規化。
    """
    if dry_run:
        return {"dry_run": True, "payload": payload}
    url = webhook_url.replace("discordapp.com", "discord.com")
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, method="POST",
        headers={"Content-Type": "application/json",
                 "User-Agent": "suimen-alerts/1.0 (+https://boatrace)"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return {"status": r.status}
