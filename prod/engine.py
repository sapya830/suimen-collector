"""1レース分の判断を行い、ログに残す。購入はしない。
モデルは「候補を返す関数」として差し込む（採用済みモデルが無い間は未登録）。
  candidates_fn(race_id) -> [{bet_type, combo, odds, p}]
"""
from __future__ import annotations
from datetime import datetime
from typing import Callable
from . import ledger
from .rules import Config, Decision, decide, load_config

MODEL_REGISTRY: dict[str, Callable[[int], list]] = {}   # 承認後にモデル名→候補関数を登録する


def run_race(conn, race_id: int, race_date: str, cfg: Config | None = None,
             candidates_fn: Callable[[int], list] | None = None,
             now: datetime | None = None) -> Decision:
    cfg = cfg or load_config()
    if ledger.already_decided(conn, race_id):
        return Decision(status="duplicate", reasons=["判断済み"])
    state = ledger.current_state(conn, race_date)
    candidates: list = []
    if cfg.enabled:
        fn = candidates_fn or MODEL_REGISTRY.get(cfg.model_name)
        if fn is None:
            d = Decision(status="disabled", reasons=[f"モデル未登録: {cfg.model_name}"])
            ledger.record(conn, race_id, cfg, state, d, now); return d
        try:
            candidates = fn(race_id) or []
        except Exception as e:
            d = Decision(status="error", reasons=[f"候補取得失敗: {e}"])
            ledger.record(conn, race_id, cfg, state, d, now); return d
    d = decide(cfg, state, candidates)
    ledger.record(conn, race_id, cfg, state, d, now)
    return d
