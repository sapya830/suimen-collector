"""COMBO-Q8（2連複・組み合わせ8セル）Phase 0 の前向き記録。購入なし・買い目なし。2026-12-13 追加。
仕様: 事前登録「COMBO-Q8」（2026-12-13 23:02 JST 封印、reports/prereg_combo_q8_2026-12-13.md、
ハッシュ reports/seal_combo_q8_2026-12-13.md）。

Phase 0 で保存するもの（封印文書 §2-1・§2-5・§0-2・§5）
- 判断時刻（締切58秒前〜締切）に使える板の取得時刻: 3連単 t3（締切60〜180秒前の最後の1枚）、
  2連複 t2（締切270〜150秒前の最後の1枚）、3連単 t3'（締切420〜240秒前の最後の1枚）。板の中身は odds_ts に残っている。
- 固定モデル（ml/models/combo_q8、展示後）の6艇の1着確率 p。期別成績が 1/1 に切り替わるため、判断時点で保存する。
- 共通除外の判定（6艇・板の欠け・時刻差・モデルの特徴量欠け）。
回収率・的中率・払戻は扱わない（Phase 0 は買い目を作らない）。TMQ-150 とその他の paper には触れない。
"""
from __future__ import annotations
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

RULE = {"name": "COMBO-Q8", "sealed_at": "2026-12-13T23:02+09:00", "phase": "0",
        "start_date": "2026-12-15",
        "t3_window": [60, 180], "t2_window": [150, 270], "t3b_window": [240, 420], "max_pair_gap_sec": 150,
        "models_dir": "ml/models/combo_q8", "stage": "post"}
_ROOT = Path(__file__).resolve().parent.parent
_CODE_FILES = ["ml/features.py", "ml/predict.py", "ml/trifecta.py", "ml/paper_combo_q8.py"]
_MODEL_FILES = ["model_post.txt", "features_post.json", "calibrator_post.pkl"]

DDL = """
CREATE TABLE IF NOT EXISTS combo_q8_snap (
  race_id INTEGER PRIMARY KEY, race_date TEXT, decided_at TEXT,
  t3_at TEXT, t2_at TEXT, t3b_at TEXT, gap_sec REAL,
  status TEXT, note TEXT, p_json TEXT, missing_features TEXT,
  model_sha TEXT, code_sha TEXT, rule TEXT);
"""


def _sha(paths) -> str:
    h = hashlib.sha256()
    for p in paths:
        h.update(Path(p).read_bytes())
    return h.hexdigest()


def model_sha() -> str:
    return _sha([_ROOT / RULE["models_dir"] / f for f in _MODEL_FILES])


def code_sha() -> str:
    return _sha([_ROOT / f for f in _CODE_FILES])


def ensure_tables(conn):
    conn.executescript(DDL); conn.commit()


def _ts(s: str) -> datetime:
    t = datetime.fromisoformat(s)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _close_utc(conn, race_id):
    r = conn.execute("SELECT race_date, close_at FROM race WHERE id=?", (race_id,)).fetchone()
    if not r or not r[1]:
        return None, None
    return r[0], (datetime.strptime(f"{r[0]} {r[1]}", "%Y-%m-%d %H:%M") - timedelta(hours=9)).replace(tzinfo=timezone.utc)


def _last_in(conn, race_id, bet_type, cu, lo, hi):
    """締切 hi〜lo 秒前（両端含む）に取得した板のうち最後の1枚の fetched_at。"""
    ts = [x[0] for x in conn.execute(
        "SELECT DISTINCT fetched_at FROM odds_ts WHERE race_id=? AND bet_type=?", (race_id, bet_type))]
    ok = [t for t in ts if lo <= (cu - _ts(t)).total_seconds() <= hi]
    return max(ok, key=_ts) if ok else None


def _n_valid(conn, race_id, bet_type, t):
    return conn.execute("SELECT count(*) FROM odds_ts WHERE race_id=? AND bet_type=? AND fetched_at=? "
                        "AND odds IS NOT NULL AND odds>0", (race_id, bet_type, t)).fetchone()[0]


def evaluate_race(conn, race_id: int, predict=True) -> dict:
    d, cu = _close_utc(conn, race_id)
    out = {"race_date": d, "status": "exclude", "p": None, "missing": None}
    if cu is None:
        return {**out, "note": "close_at無し"}
    n_boat = conn.execute("SELECT count(*) FROM program_entry WHERE race_id=?", (race_id,)).fetchone()[0]
    t3 = _last_in(conn, race_id, "3t", cu, *RULE["t3_window"])
    t2 = _last_in(conn, race_id, "2f", cu, *RULE["t2_window"])
    t3b = _last_in(conn, race_id, "3t", cu, *RULE["t3b_window"])
    out.update(t3_at=t3, t2_at=t2, t3b_at=t3b)
    gap = abs((_ts(t3) - _ts(t2)).total_seconds()) if t3 and t2 else None
    out["gap_sec"] = gap
    reasons = []
    if n_boat != 6:
        reasons.append(f"出走{n_boat}艇")
    if not t3:
        reasons.append("3連単60秒前の板なし")
    elif _n_valid(conn, race_id, "3t", t3) != 120:
        reasons.append("3連単(t3)120点そろわず")
    if not t2:
        reasons.append("2連複3分前の板なし")
    elif _n_valid(conn, race_id, "2f", t2) != 15:
        reasons.append("2連複15点そろわず")
    if not t3b:
        reasons.append("3連単5分前の板なし")
    elif _n_valid(conn, race_id, "3t", t3b) != 120:
        reasons.append("3連単(t3')120点そろわず")
    if gap is not None and gap > RULE["max_pair_gap_sec"]:
        reasons.append(f"時刻差{gap:.0f}秒>150")
    # モデルの予測は除外理由があっても保存する（Phase 0 の欠測内訳を後で見られるように）
    if predict and n_boat == 6:
        try:
            from ml.predict import predict_win_probs
            wp = predict_win_probs(conn, race_id, RULE["stage"], str(_ROOT / RULE["models_dir"]))
            if wp is None:
                reasons.append("モデル予測不可")
            else:
                out["p"] = [round(float(x), 6) for x in wp.sort_values("lane")["p"]]
                out["missing"] = list(wp.attrs.get("missing_features", []))
                if out["missing"]:
                    reasons.append(f"特徴量欠け{len(out['missing'])}")
        except Exception as e:
            reasons.append(f"モデル例外:{type(e).__name__}")
    elif not predict:
        reasons.append("予測未実行(dry)")
    if not reasons:
        out["status"] = "ok"
    out["note"] = "／".join(reasons)
    return out


def record(conn, race_id: int) -> dict:
    r = evaluate_race(conn, race_id)
    conn.execute(
        "INSERT OR IGNORE INTO combo_q8_snap(race_id, race_date, decided_at, t3_at, t2_at, t3b_at, gap_sec, status, note,"
        " p_json, missing_features, model_sha, code_sha, rule) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (race_id, r["race_date"], datetime.now(timezone.utc).isoformat(timespec="seconds"),
         r.get("t3_at"), r.get("t2_at"), r.get("t3b_at"), r.get("gap_sec"), r["status"], r["note"],
         json.dumps(r["p"]) if r["p"] is not None else None,
         json.dumps(r["missing"], ensure_ascii=False) if r["missing"] is not None else None,
         model_sha(), code_sha(), json.dumps(RULE, ensure_ascii=False)))
    conn.commit()
    return r


def summary(conn, race_date: str | None = None) -> dict:
    """件数だけを返す（回収率・的中率は扱わない）。"""
    w, a = ("WHERE race_date=?", (race_date,)) if race_date else ("", ())
    rows = conn.execute(f"SELECT status, note FROM combo_q8_snap {w}", a).fetchall()
    ok = sum(1 for s, _ in rows if s == "ok")
    reasons = {}
    for s, n in rows:
        if s != "ok":
            for x in (n or "").split("／"):
                key = re.sub(r"\d+", "N", x.split(":")[0])
                reasons[key] = reasons.get(key, 0) + 1
    shas = conn.execute(f"SELECT DISTINCT model_sha, code_sha FROM combo_q8_snap {w}", a).fetchall()
    return {"date": race_date or "all", "races": len(rows), "ok": ok,
            "missing_rate": round(1 - ok / len(rows), 4) if rows else None,
            "exclude_reasons": reasons, "distinct_sha": len(shas)}
