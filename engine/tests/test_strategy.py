import unittest
import numpy as np
import pandas as pd
from bot import config as c
from research import backtest
from bot.strategy import signals, weight


def fake(n=400, seed=1):
    r = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(r.normal(0.001, 0.03, n)))
    open_ = np.r_[100, close[:-1]]
    return pd.DataFrame(dict(open=open_, close=close,
                             high=np.maximum(open_, close) * 1.01, low=np.minimum(open_, close) * 0.99),
                        index=pd.date_range("2020-01-01", periods=n, tz="UTC"))


class T(unittest.TestCase):
    def test_no_look_ahead(self):
        d = fake()
        full = signals(d)
        for t in (100, 250, 399):
            changed = d.copy()
            changed.iloc[t + 1:] *= 7
            pd.testing.assert_frame_equal(signals(changed).iloc[:t + 1], full.iloc[:t + 1])

    def test_breakout_excludes_signal_day(self):
        d = pd.DataFrame(dict(open=1.0, high=10.0, low=5.0, close=7.0), index=range(80))
        d.loc[70, ["close", "high"]] = [11.0, 12.0]
        d.loc[75, ["close", "low"]] = [4.0, 3.0]
        s = signals(d)
        self.assertEqual(list(s.index[s.entry]), [70])
        self.assertEqual(list(s.index[s.exit]), [75])

    def test_weight(self):
        self.assertEqual(weight(0.2), 0.5)
        self.assertAlmostEqual(weight(0.8), 0.25)
        self.assertEqual(weight(float("nan")), 0)

    def one_trade(self, after):
        """Flat at 7, breakout to 11 on day 80, then `after` rows (o,h,l,c)."""
        rows = [(7, 7.1 + i % 2 * .1, 6.9, 7 + i % 2 * .1) for i in range(80)] + [(7, 11, 7, 11)] + after
        d = pd.DataFrame(rows, columns=["open", "high", "low", "close"],
                         index=pd.date_range("2020-01-01", periods=len(rows), tz="UTC"), dtype=float)
        return d, *backtest.run({"X": d})

    def test_fill_next_open_and_costs(self):
        d, curve, tr, _ = self.one_trade([(12, 13, 12, 13)])
        w = weight(signals(d).vol.iloc[80])
        cost = 10_000 * w
        got = cost * .999 / (12 * 1.0005) * 13 * .9995 * .999
        self.assertAlmostEqual(tr.pnl[0], got - cost, places=6)
        self.assertAlmostEqual(curve.iloc[-1], 10_000 + got - cost, places=6)

    def test_stop_and_gap(self):
        for after, px in (([(12, 12, 9, 10)], 12 * 1.0005 * .8), ([(12, 12, 11, 11), (8, 9, 7, 8)], 8)):
            _, _, tr, _ = self.one_trade(after)
            self.assertEqual(tr.why[0], "stop")
            self.assertAlmostEqual(tr.ret[0], .999 / (12 * 1.0005) * px * .9995 * .999 - 1, places=9)


if __name__ == "__main__":
    unittest.main()
