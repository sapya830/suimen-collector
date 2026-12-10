"""購入ルールの読み込みと機械的な適用。
- 設定は prod/config/live_rules.json。enabled=false、または必須項目・承認情報が欠けていれば必ず無効（fail-safe）。
- 出力は「シグナル」のみ。購入・投票処理は持たない。
- 状態（当日の使用額・連敗数）は呼び出し側が渡す（prod/ledger.py がログから算出）。
"""
from __future__ import annotations
import hashlib, json
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent / "config" / "live_rules.json"
REQUIRED_RULE = ["bet_types", "ev_threshold", "max_odds", "stake_per_bet",
                 "max_bets_per_race", "daily_cap_yen", "stop_after_consecutive_losses"]
REQUIRED_APPROVAL = ["approved_by", "approved_at", "change_report"]


class ConfigError(ValueError):
    pass


@dataclass
class Config:
    raw: dict
    enabled: bool
    reason: str          # 無効の理由（有効なら "ok"）
    hash: str

    @property
    def rule(self) -> dict:
        return self.raw.get("rule", {})

    @property
    def model_name(self):
        return (self.raw.get("model") or {}).get("name")


def _validate(cfg: dict) -> None:
    if not cfg.get("enabled"):
        raise ConfigError("enabled=false")
    miss = [k for k in REQUIRED_APPROVAL if not cfg.get(k)]
    if miss:
        raise ConfigError(f"承認情報なし: {miss}")
    if not (cfg.get("model") or {}).get("name"):
        raise ConfigError("model.name なし")
    r = cfg.get("rule") or {}
    miss = [k for k in REQUIRED_RULE if r.get(k) in (None, [], "")]
    if miss:
        raise ConfigError(f"ルール未設定: {miss}")
    for k in ["ev_threshold", "max_odds", "stake_per_bet", "max_bets_per_race",
              "daily_cap_yen", "stop_after_consecutive_losses"]:
        if not isinstance(r[k], (int, float)) or r[k] <= 0:
            raise ConfigError(f"{k} は正の数: {r[k]!r}")
    if r["stake_per_bet"] % 100:
        raise ConfigError("stake_per_bet は100円単位")
    if r["stake_per_bet"] > r["daily_cap_yen"]:
        raise ConfigError("stake_per_bet > daily_cap_yen")


def load_config(path: Path | str = CONFIG_PATH) -> Config:
    """読めない・不正な設定は例外にせず「無効」として返す。"""
    try:
        text = Path(path).read_text(encoding="utf-8")
        raw = json.loads(text)
    except Exception as e:
        return Config({}, False, f"設定読込失敗: {e}", "")
    h = hashlib.sha256(json.dumps(raw, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
    try:
        _validate(raw)
    except ConfigError as e:
        return Config(raw, False, str(e), h)
    return Config(raw, True, "ok", h)


@dataclass
class State:
    race_date: str
    spent_yen: int = 0
    consecutive_losses: int = 0


@dataclass
class Decision:
    status: str                       # disabled / stopped_streak / daily_cap_reached / no_bet / signal
    reasons: list = field(default_factory=list)
    signals: list = field(default_factory=list)   # [{bet_type, combo, odds, p, ev, stake}]
    n_candidates: int = 0
    n_passed: int = 0


def decide(cfg: Config, state: State, candidates: list[dict]) -> Decision:
    """candidates: [{bet_type, combo, odds, p}]（p はモデルの確率）。"""
    d = Decision(status="no_bet", n_candidates=len(candidates))
    if not cfg.enabled:
        d.status = "disabled"; d.reasons.append(cfg.reason); return d
    r = cfg.rule
    if state.consecutive_losses >= r["stop_after_consecutive_losses"]:
        d.status = "stopped_streak"; d.reasons.append(f"連敗{state.consecutive_losses}"); return d
    stake = int(r["stake_per_bet"])
    if state.spent_yen + stake > r["daily_cap_yen"]:
        d.status = "daily_cap_reached"; d.reasons.append(f"使用{state.spent_yen}円"); return d

    passed = []
    for c in candidates:
        try:
            odds, p = float(c["odds"]), float(c["p"])
        except (KeyError, TypeError, ValueError):
            continue
        if c.get("bet_type") not in r["bet_types"] or not (odds > 0) or not (0 <= p <= 1):
            continue
        if odds >= r["max_odds"]:
            continue
        ev = p * odds
        if ev <= r["ev_threshold"]:
            continue
        passed.append({"bet_type": c["bet_type"], "combo": str(c["combo"]),
                       "odds": odds, "p": p, "ev": round(ev, 4)})
    d.n_passed = len(passed)
    passed.sort(key=lambda x: (-x["ev"], x["combo"]))
    if len(passed) > r["max_bets_per_race"]:
        d.reasons.append(f"1レース上限で{len(passed)}→{int(r['max_bets_per_race'])}")
        passed = passed[: int(r["max_bets_per_race"])]
    room = int((r["daily_cap_yen"] - state.spent_yen) // stake)
    if len(passed) > room:
        d.reasons.append(f"1日上限で{len(passed)}→{room}")
        passed = passed[:room]
    for x in passed:
        x["stake"] = stake
    d.signals = passed
    d.status = "signal" if passed else "no_bet"
    return d
