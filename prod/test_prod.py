"""ダミーデータでのテスト（本番DBは使わない）。 python3 -m unittest prod.test_prod -v"""
import copy, json, tempfile, unittest
from datetime import datetime, timedelta
from pathlib import Path
from prod import engine, ledger
from prod.rules import CONFIG_PATH, load_config, decide, State

ENABLED = {
    "version": 1, "enabled": True, "approved_by": "test", "approved_at": "2026-12-10",
    "change_report": "reports/change_dummy.md", "model": {"name": "dummy", "path": None},
    "rule": {"bet_types": ["3t"], "ev_threshold": 1.0, "max_odds": 30, "stake_per_bet": 100,
             "max_bets_per_race": 3, "daily_cap_yen": 500, "stop_after_consecutive_losses": 3},
}
CANDS = [
    {"bet_type": "3t", "combo": "1-2-3", "odds": 8.0, "p": 0.15},   # EV1.20 採用
    {"bet_type": "3t", "combo": "1-3-2", "odds": 12.0, "p": 0.10},  # EV1.20 採用
    {"bet_type": "3t", "combo": "2-1-3", "odds": 20.0, "p": 0.04},  # EV0.80 不採用
    {"bet_type": "3t", "combo": "4-5-6", "odds": 80.0, "p": 0.02},  # オッズ上限で不採用
    {"bet_type": "2t", "combo": "1-2", "odds": 5.0, "p": 0.5},      # 券種外
    {"bet_type": "3t", "combo": "1-2-4", "odds": None, "p": 0.3},   # 欠損
]


def cfg_of(d, tmp):
    p = Path(tmp) / "c.json"; p.write_text(json.dumps(d), encoding="utf-8"); return load_config(p)


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.conn = ledger.connect(Path(self.tmp) / "live.db")
        self.cfg = cfg_of(ENABLED, self.tmp)
        self.t0 = datetime(2026, 12, 10, 10, 0)

    def test_shipped_config_is_disabled(self):
        c = load_config(CONFIG_PATH)
        self.assertFalse(c.enabled)
        self.assertEqual(decide(c, State("2026-12-10"), CANDS).status, "disabled")

    def test_invalid_configs_disable(self):
        bad = copy.deepcopy(ENABLED); bad["approved_by"] = None
        self.assertFalse(cfg_of(bad, self.tmp).enabled)
        bad = copy.deepcopy(ENABLED); bad["rule"]["ev_threshold"] = None
        self.assertFalse(cfg_of(bad, self.tmp).enabled)
        bad = copy.deepcopy(ENABLED); bad["rule"]["stake_per_bet"] = 150
        self.assertFalse(cfg_of(bad, self.tmp).enabled)
        self.assertFalse(load_config(Path(self.tmp) / "none.json").enabled)

    def test_filter_ev_odds_type(self):
        d = decide(self.cfg, State("2026-12-10"), CANDS)
        self.assertEqual(d.status, "signal")
        self.assertEqual([s["combo"] for s in d.signals], ["1-2-3", "1-3-2"])

    def test_per_race_cap(self):
        many = [{"bet_type": "3t", "combo": f"1-2-{i}", "odds": 10, "p": 0.11 + i / 100} for i in range(3, 7)]
        d = decide(self.cfg, State("2026-12-10"), many)
        self.assertEqual(len(d.signals), 3)
        self.assertEqual(d.signals[0]["combo"], "1-2-6")  # EV順

    def test_daily_cap(self):
        d = decide(self.cfg, State("2026-12-10", spent_yen=400), CANDS)
        self.assertEqual(len(d.signals), 1)
        d = decide(self.cfg, State("2026-12-10", spent_yen=500), CANDS)
        self.assertEqual(d.status, "daily_cap_reached")

    def test_streak_stop_and_log(self):
        cfg = cfg_of({**ENABLED, "rule": {**ENABLED["rule"], "daily_cap_yen": 10000}}, self.tmp)
        fn = lambda rid: CANDS
        for i in range(3):   # 3レース連続で不的中
            d = engine.run_race(self.conn, 100 + i, "2026-12-10", cfg, fn, self.t0 + timedelta(minutes=i))
            self.assertEqual(d.status, "signal")
            ledger.settle(self.conn, 100 + i, {"3t": ("6-5-4", 50000)})
        st = ledger.current_state(self.conn, "2026-12-10")
        self.assertEqual((st.spent_yen, st.consecutive_losses), (600, 3))
        d = engine.run_race(self.conn, 200, "2026-12-10", cfg, fn, self.t0 + timedelta(minutes=10))
        self.assertEqual(d.status, "stopped_streak")
        # 翌日はリセット
        d = engine.run_race(self.conn, 300, "2026-12-11", cfg, fn, self.t0 + timedelta(days=1))
        self.assertEqual(d.status, "signal")

    def test_hit_resets_streak_and_payout(self):
        fn = lambda rid: CANDS
        engine.run_race(self.conn, 1, "2026-12-10", self.cfg, fn, self.t0)
        ledger.settle(self.conn, 1, {"3t": ("9-9-9", 100)})
        engine.run_race(self.conn, 2, "2026-12-10", self.cfg, fn, self.t0 + timedelta(minutes=5))
        ledger.settle(self.conn, 2, {"3t": ("1-3-2", 1200)})
        self.assertEqual(ledger.current_state(self.conn, "2026-12-10").consecutive_losses, 0)
        hit, pay = self.conn.execute("SELECT hit, payout FROM live_decisions WHERE race_id=2").fetchone()
        self.assertEqual((hit, pay), (1, 1200))

    def test_every_decision_logged(self):
        engine.run_race(self.conn, 1, "2026-12-10", load_config(CONFIG_PATH), None, self.t0)   # 無効
        engine.run_race(self.conn, 2, "2026-12-10", self.cfg, None, self.t0)                   # モデル未登録
        engine.run_race(self.conn, 3, "2026-12-10", self.cfg, lambda r: 1 / 0, self.t0)        # 例外
        engine.run_race(self.conn, 4, "2026-12-10", self.cfg, lambda r: [], self.t0)            # 候補なし
        rows = dict(self.conn.execute("SELECT race_id, status FROM live_decisions").fetchall())
        self.assertEqual(rows, {1: "disabled", 2: "disabled", 3: "error", 4: "no_bet"})
        self.assertEqual(engine.run_race(self.conn, 4, "2026-12-10", self.cfg, lambda r: CANDS).status, "duplicate")
        r = self.conn.execute("SELECT config_hash, state_before FROM live_decisions WHERE race_id=4").fetchone()
        self.assertTrue(r[0]); self.assertIn("spent_yen", r[1])


if __name__ == "__main__":
    unittest.main()
