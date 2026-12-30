import unittest
from unittest import mock
import pandas as pd
from bot.snapshot import build, remember, short
from bot.state import State


class T(unittest.TestCase):
    def setUp(self):
        self.st, self.n = State(":memory:"), 0
        for k, v in dict(epoch=2, cash="900", positions={}, killed=False).items():
            self.st.set("f." + k, v)

    def add(self, symbol, purpose, quote, candle="x", epoch=2, applied=1):
        self.n += 1
        self.st.add(cid=f"f{epoch}-{symbol}-{purpose}-{self.n}", ledger="f", symbol=symbol, purpose=purpose,
                    candle=candle, created=0, finished=self.n if applied else None, applied=applied,
                    filled="1" if applied else "0", quote=str(quote), stop="80", status="x")

    def rows(self):
        m = build(self.st, price=lambda s: 120.0)["modes"]["f"]
        return m, m["trades"]

    def test_pairs_buys_with_their_sales(self):
        self.add("BTCUSDT", "entry", 999, epoch=1)  # an earlier test: ignored
        self.add("BTCUSDT", "entry", 100)
        self.add("ETHUSDT", "entry", 50)
        self.add("BTCUSDT", "trim", 30)
        self.add("BTCUSDT", "stop", 60)
        self.add("BTCUSDT", "entry", 200)
        self.add("BTCUSDT", "exit", 210)
        self.add("ETHUSDT", "exit", 55, candle="end")
        _, r = self.rows()
        self.assertEqual([(x["coin"], x["bought"], x["sold"], x["result"], x["why"]) for x in r],
                         [("BTC", 200, 210, 10, "Signal"), ("ETH", 50, 55, 5, "Test end"), ("BTC", 100, 90, -10, "Stop")])

    def test_open_position_is_valued_with_its_stop(self):
        self.add("SOLUSDT", "entry", 100)
        self.add("SOLUSDT", "stop", 0, applied=0)
        self.st.set("f.positions", {"SOLUSDT": dict(qty="1", price=100.0)})
        m, r = self.rows()
        self.assertEqual((r[0]["closed"], r[0]["value"], r[0]["result"], r[0]["stop"]), (None, 120, 20, 80))
        self.assertEqual(m["balance"], 1020)
        self.assertAlmostEqual(m["fees"], 0.22)  # 0.1% of 100 bought and of 120 still to sell

    def test_market_is_equal_hold_since_start_and_resets_with_a_new_test(self):
        frame = lambda x: pd.DataFrame(dict(high=[1.0] * 60, close=[x] * 60))
        go = lambda a, b: build(self.st, "f", {"AUSDT": frame(a), "BUSDT": frame(b)})["modes"]["f"]["market"]
        self.assertEqual(go(10.0, 20.0), 0)
        self.assertAlmostEqual(go(11.0, 20.0), 0.05)
        self.st.set("f.epoch", 3)
        self.assertEqual(go(11.0, 20.0), 0)

    def test_open_coin_has_recent_prices_and_test_health(self):
        self.add("AUSDT", "entry", 100)
        self.st.set("f.positions", {"AUSDT": dict(qty="1", price=100.0)})
        self.st.set("f.test", dict(hours=168, active=7200, ok=9, error=1, halt=1, no_net=60, paused=5))
        frame = pd.DataFrame(dict(high=[1.0] * 60, close=[i / 3 for i in range(60)]))
        m = build(self.st, "f", {"AUSDT": frame}, price=lambda s: 120.0)["modes"]["f"]
        self.assertEqual((len(m["trades"][0]["spark"]), m["trades"][0]["spark"][-1]), (48, 59 / 3))
        self.assertEqual(m["test"], dict(hours=168, done=2, ok=9, failed=2, offline=60, off=5))
        self.assertEqual(short({"a": [1 / 3, 1798642588.99, None, True, "x"]}), {"a": [0.33333333, 1798642589, None, True, "x"]})

    def test_curve_stays_short_and_restarts_with_a_new_test(self):
        clock = [0.0]
        with mock.patch("bot.snapshot.time.time", lambda: clock[0]):
            for i in range(1500):
                clock[0] += 60
                remember(self.st, "f", i / 1e4, 0.0)
        p = self.st.get("f.history")["points"]
        self.assertLessEqual(len(p), 300)
        self.assertGreater(len(p), 100)
        self.assertEqual([len(self.st.get("f.history")["recent"]), self.st.get("f.history")["recent"][-1][0]], [180, 90000])
        self.assertEqual([x[0] for x in p], sorted({x[0] for x in p}))
        self.assertLess(p[0][0], 1000); self.assertGreater(p[-1][0], 88000)
        self.st.set("f.epoch", 3)
        remember(self.st, "f", 0.0, 0.0)
        self.assertEqual(len(self.st.get("f.history")["points"]), 1)


if __name__ == "__main__":
    unittest.main()
