"""X(Twitter)への予想テキスト自動投稿。

注目レース(信号発火)の予想を、免責つきテキストで X API v2 に投稿する。
リンクは入れない（テキストのみ＝投稿コスト最小 / 無料枠 or $0.015/件）。

認証は OAuth 1.0a User Context（自分のアカウントで投稿）。tweepy を使う:
  pip install tweepy
必要キー(4つ): api_key, api_secret, access_token, access_token_secret
（X Developer Portal でアプリ作成→ユーザー認証設定→Keys and tokens で発行）

■ 正直な位置づけ（公開投稿なので必須）
  予想は黒字化が実証できていない（回収率0.80）。自動公開する以上、
  免責「AI予想・参考情報。舟券は自己責任で。」を必ず本文に入れる。
"""
from __future__ import annotations

DISCLAIMER = "※AI予想・参考情報。舟券は自己責任で。"


def format_tweet(race_meta: dict, result: dict) -> str:
    """信号結果を280字以内のツイート本文へ。リンクなし。"""
    venue = race_meta.get("venue", "?")
    rno = race_meta.get("rno", "?")
    close = race_meta.get("close_at")
    head = f"🚤{venue}{rno}R" + (f"（締切{close}）" if close else "")
    # ツイート用の短い信号表現（先頭2つまで）
    short = {"妙味/乖離": lambda s: f"妙味 {s['combo']} AI{s['prob']*100:.0f}%×{s['odds']:.0f}倍",
             "大荒れ予感": lambda s: f"荒れ予感 本命薄(最有力{s['max_win']*100:.0f}%)",
             "本命妙味": lambda s: f"本命堅×好配当 {s['combo']} {s['odds']:.1f}倍"}
    body = [head]
    for s in result["signals"][:2]:
        body.append("・" + short.get(s["type"], lambda x: x.get("msg", ""))(s))
    tags = f"\n#競艇 #ボートレース #{venue}"
    text = "\n".join(body) + tags + "\n" + DISCLAIMER
    return text[:280]


def post_tweet(creds: dict, text: str, dry_run: bool = False) -> dict:
    """X API v2 に投稿。dry_run=True なら投稿せず本文を返す。"""
    if dry_run:
        return {"dry_run": True, "text": text}
    try:
        import tweepy
    except ImportError:
        return {"error": "tweepy 未導入: pip install tweepy"}
    need = ("api_key", "api_secret", "access_token", "access_token_secret")
    if not all(creds.get(k) for k in need):
        return {"error": "Xのキーが不足（api_key/api_secret/access_token/access_token_secret）"}
    client = tweepy.Client(
        consumer_key=creds["api_key"], consumer_secret=creds["api_secret"],
        access_token=creds["access_token"], access_token_secret=creds["access_token_secret"])
    r = client.create_tweet(text=text)
    return {"id": r.data.get("id") if getattr(r, "data", None) else None}
