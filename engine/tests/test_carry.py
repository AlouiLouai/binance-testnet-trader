import unittest
import pandas as pd
from bot import config as c
from research.carry import simulate

IDX = pd.date_range("2024-01-01", periods=60, tz="UTC")


def market(prices, rate, gap=None):
    s = pd.DataFrame(dict(open=prices, close=prices), index=IDX, dtype=float)
    p = s.assign(high=s.close, low=s.close, funding=rate)
    if gap is not None:
        p["open"] = p["close"] = p["high"] = s.close * (1 + pd.Series(gap, IDX))
    return {"XUSDT": s}, {"XUSDT": p}


def go(m, **k):
    return simulate(*m, lambda t: ["XUSDT"], IDX[0], IDX[-1], **k)


COST = .001 + .0005 + .003


class T(unittest.TestCase):
    def test_flat_price_earns_exactly_funding_less_costs(self):
        curve, _, info = go(market([100] * 60, .001))
        n = 10_000 / 15
        self.assertEqual(info["trades"], 1)
        self.assertAlmostEqual(curve.iloc[-1], 10_000 + n * (.001 * 53 - 2 * COST), places=6)  # 7 days to learn

    def test_price_moves_cancel(self):
        up = [100 + i * .3 for i in range(60)]
        with_f, _, _ = go(market(up, .001))
        self.assertLess(abs(with_f.iloc[-1] - go(market([100] * 60, .001))[0].iloc[-1]), 5)

    def test_low_funding_never_trades(self):
        curve, _, info = go(market([100] * 60, .0001))
        self.assertEqual((info["trades"], curve.iloc[-1]), (0, 10_000))

    def test_exits_when_funding_fades(self):
        _, _, info = go(market([100] * 60, [.001] * 20 + [-.001] * 40))
        self.assertEqual(info["trades"], 1)
        self.assertLess(info["avg_positions"], .4)

    def test_widening_gap_loses(self):
        gap = [0] * 30 + [.05] * 30
        a, b = go(market([100] * 60, .001, gap))[0].iloc[-1], go(market([100] * 60, .001))[0].iloc[-1]
        self.assertAlmostEqual(b - a, 10_000 / 15 * .05, delta=3)

    def test_spike_counts_as_liquidation(self):
        self.assertEqual(go(market([100] * 30 + [150] * 30, .001))[2]["liquidations"], 0)  # reset at open first
        s, p = market([100] * 60, .001)
        p["XUSDT"].iloc[30, p["XUSDT"].columns.get_loc("high")] = 150
        self.assertEqual(go((s, p))[2]["liquidations"], 1)


if __name__ == "__main__":
    unittest.main()
