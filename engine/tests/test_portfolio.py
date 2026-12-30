import json
import unittest
import numpy as np
import pandas as pd
from bot import config as c
from research import backtest as v1
from research.portfolio import simulate, without_trades, basket
from bot.strategy import signals, weight, weight_v2
from bot.universe import allowed, monthly_top, segments


def frame(rows, start="2020-01-01"):
    d = pd.DataFrame(rows, columns=["open", "high", "low", "close"], dtype=float,
                     index=pd.date_range(start, periods=len(rows), tz="UTC"))
    d["quote_volume"] = 1e6
    return d


def breakout(after):
    return frame([(7, 7.1 + i % 2 * .1, 6.9, 7 + i % 2 * .1) for i in range(80)] + [(7, 11, 7, 11)] + after)


def run(d, **k):
    k.setdefault("size", lambda v: 0.1)
    k.setdefault("slip", lambda a: 0.0)
    return simulate({"X": d, "Z": frame([(1, 1, 1, 1)] * 200)}, lambda t: ["X"], d.index[75], **k)


class T(unittest.TestCase):
    def test_entry_and_stop(self):
        curve, tr, _ = run(breakout([(12, 12, 9, 10)] + [(10, 10, 10, 10)] * 3))
        self.assertEqual(list(tr.why), ["stop"])
        self.assertAlmostEqual(tr.pnl[0], 1000 * (.999 / 12 * 9.6 * .99 * .999 - 1))
        self.assertAlmostEqual(curve.iloc[-1], 10_000 + tr.pnl[0])

    def test_gap_through_stop_fills_at_open(self):
        _, tr, _ = run(breakout([(12, 12, 11, 12), (6, 7, 5, 6)]))
        self.assertAlmostEqual(tr.pnl[0], 1000 * (.999 / 12 * 6 * .99 * .999 - 1))

    def test_trim_sells_to_target(self):
        d = breakout([(12, 12, 11, 12), (12, 30, 12, 30), (30, 30, 30, 30)] + [(30, 31, 29, 30)] * 116)  # as long as the filler, so not delisted
        _, off, _ = run(d, trim_at=None)
        curve, on, contrib = run(d)
        q = 1000 * .999 / 12
        eq = 9000 + q * 30
        sold = q - eq * .1 / 30
        self.assertAlmostEqual(on.pnl[0], (sold + q - sold) * 30 * .999 - 1000)
        self.assertAlmostEqual(off.pnl[0], on.pnl[0])  # flat price afterwards: same money
        self.assertAlmostEqual(without_trades(curve, contrib, {0}), 0, places=12)

    def test_trimmed_position_loses_less(self):
        d = breakout([(12, 12, 11, 12), (12, 30, 12, 30), (30, 30, 30, 30), (10, 10, 9.7, 10), (10, 10, 9.7, 10)])
        self.assertGreater(run(d)[1].pnl[0], run(d, trim_at=None)[1].pnl[0])

    def test_delisting_sells_at_ten_percent_less(self):
        _, tr, _ = run(breakout([(12, 12, 11, 12), (12, 12, 11, 11)]))
        self.assertEqual(tr.why[0], "delisted")
        self.assertAlmostEqual(tr.pnl[0], 1000 * (.999 / 12 * 11 * .9 * .999 - 1))

    def test_entries_share_cash_pro_rata(self):
        d = breakout([(12, 12, 12, 12)] * 2)
        curve, tr, _ = simulate({"X": d, "Y": d}, lambda t: ["X", "Y"], d.index[75], size=lambda v: .8, trim_at=None)
        self.assertEqual(list(tr.cost), [5000, 5000])

    def test_contributions_explain_the_whole_curve(self):
        r = np.random.default_rng(3)
        segs = {}
        for n in "ABCD":
            cl = 100 * np.exp(np.cumsum(r.normal(.002, .05, 900)))
            op = np.r_[100, cl[:-1]]
            segs[n] = frame(np.c_[op, np.maximum(op, cl) * 1.02, np.minimum(op, cl) * .98, cl])
        curve, tr, contrib = simulate(segs, lambda t: list("ABCD"), segs["A"].index[130])
        self.assertGreater(len(tr), 20)
        self.assertEqual(len(set(tr.id)), len(tr))
        self.assertAlmostEqual(tr.pnl.sum(), curve.iloc[-1] - c.START_CASH, places=6)
        self.assertAlmostEqual(without_trades(curve, contrib, set(tr.id)), 0, places=9)
        # Changing the future must not change the past.
        cut = curve.index[400]
        changed = {n: d.copy() for n, d in segs.items()}
        for d in changed.values():
            d.loc[d.index > cut, ["open", "high", "low", "close"]] *= 5
        again, _, _ = simulate(changed, lambda t: list("ABCD"), segs["A"].index[130])
        pd.testing.assert_series_equal(again[:cut], curve[:cut])

    def test_reproduces_v1(self):
        h = pd.read_pickle(c.DATA / "history.pkl")
        h = {s: h[s] for s in c.SYMBOLS}
        old, t1, _ = v1.run(h)
        new, t2, _ = simulate(h, lambda t: list(c.SYMBOLS), old.index[0], size=weight, trim_at=None,
                              slip=lambda a: .0005, stop_slip=0)
        pd.testing.assert_series_equal(old, new, check_names=False, check_freq=False, rtol=1e-9)
        published = json.loads((c.DATA / "backtest.json").read_text())["strategy"]["total"]
        self.assertAlmostEqual(v1.stats(new)["total"], published, places=6)

    def test_universe(self):
        for s in "BTC BNB ARB SHIB JUP SYRUP LUNA FTT SOL TRB".split():
            self.assertTrue(allowed(s + "USDT"), s)
        for s in "USDC BTCUP BULL ETHBEAR NVDAB SPCXB PAXG WBTC UST EUR".split():
            self.assertFalse(allowed(s + "USDT"), s)
        a, b = frame([(1, 1, 1, 1)] * 200), frame([(1, 1, 1, 1)] * 400)
        a["quote_volume"] = 5e6
        reborn = pd.concat([a, frame([(9, 9, 9, 9)] * 150, "2020-08-01")])
        segs = segments({"AUSDT": reborn, "BUSDT2": b})
        self.assertEqual(sorted(segs), ["AUSDT", "AUSDT#2", "BUSDT2"])
        top = monthly_top(segs, 1)
        self.assertEqual(min(top), pd.Timestamp("2020-05-01", tz="UTC"))
        self.assertEqual(top[pd.Timestamp("2020-07-01", tz="UTC")], ["AUSDT"])
        self.assertEqual(top[pd.Timestamp("2020-08-01", tz="UTC")], ["BUSDT2"])   # ended
        self.assertEqual(top[pd.Timestamp("2020-12-01", tz="UTC")], ["AUSDT#2"])  # 120 days again

    def test_basket_flat_prices_only_costs(self):
        segs = {n: frame([(5, 5, 5, 5)] * 100) for n in ("A", "B")}
        v = basket(segs, lambda t: ["A", "B"], segs["A"].index[0])
        self.assertTrue(9950 < v.iloc[-1] < 9980)


if __name__ == "__main__":
    unittest.main()
