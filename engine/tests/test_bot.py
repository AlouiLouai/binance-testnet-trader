"""Fault injection against a simulated exchange."""
import unittest
from unittest import mock
from decimal import Decimal as D
import numpy as np
import pandas as pd
import requests
from bot import config as c
from bot.bot import Bot, Halt, loop
from bot.exchange import Exchange, Rejected, Unknown, floor_step
from bot.state import State
from bot.test24 import Sleepwatch, replay, tick

RULE = dict(base="BTC", quote="USDT", tick="0.01", step=D("0.00001"), min_qty=D("0.00001"), min_notional=D(5), ok=True)


class Fake:
    def __init__(self):
        self.rules = {"BTCUSDT": RULE, "ETHUSDT": dict(RULE, base="ETH")}
        self.o, self.px, self.fault, self.bal = {}, 100.0, {}, {"USDT": D(1_000_000)}
        self.avg = None  # 5-minute average, if different from the price

    def price(self, s): return self.px
    def balances(self): return dict(self.bal)
    def lowest_stop(self, s): return (self.avg or self.px) * 0.8 * 1.005

    def fill(self, cid, frac=D(1)):
        o = self.o[cid]
        q = floor_step(D(o["qty"]) * frac, "0.00001")
        base = self.rules[o["symbol"]]["base"]
        buy = o["side"] == "BUY"
        fee = q * D("0.001") if buy else q * D(str(self.px)) * D("0.001")
        o.update(status="FILLED" if frac == 1 else o["status"], executedQty=str(q))
        o["fills"] = [dict(qty=str(q), quoteQty=str(q * D(str(self.px))), commission=str(fee),
                           commissionAsset=base if buy else "USDT")]
        self.bal[base] = self.bal.get(base, D(0)) + (q - fee if buy else -q)

    def order(self, **p):
        kind = "stop" if p["type"] == "STOP_LOSS" else p["side"]
        f = self.fault.get(kind, [])
        f = f.pop(0) if f else None
        if f == "reject": raise Rejected(-1013, "x")
        if f == "lost": raise Unknown("timeout")
        if kind == "stop" and float(p["stopPrice"]) < (self.avg or self.px) * 0.8:
            raise Rejected(-1013, "Filter failure: PERCENT_PRICE_BY_SIDE")  # as the real exchange does
        cid = p["newClientOrderId"]
        assert cid not in self.o and len(cid) <= 36
        self.o[cid] = dict(orderId=len(self.o) + 1, status="NEW", executedQty="0", fills=[],
                           symbol=p["symbol"], side=p["side"], qty=p["quantity"], type=p["type"])
        if p["type"] == "MARKET": self.fill(cid)
        if f == "crash": raise KeyboardInterrupt
        if f == "timeout": raise Unknown("timeout")
        return self.o[cid]

    def replace(self, old, **p):
        f = self.fault.get("swap", [])
        f = f.pop(0) if f else None
        if self.o[old]["status"] != "NEW": raise Rejected(-2022, "Order cancel-replace failed.")
        self.o[old]["status"] = "CANCELED"
        if f == "cancel only": raise Rejected(-2021, "Order cancel-replace partially failed.")
        if self.held(self.o[old]) < D(p["quantity"]): raise Rejected(-2021, "insufficient balance")
        try:
            r = self.order(**p)
        except Rejected as e:
            raise Rejected(-2021, str(e))
        if f == "timeout": raise Unknown("timeout")
        return r

    def held(self, o): return self.bal.get(self.rules[o["symbol"]]["base"], D(0))

    def cancel(self, s, cid):
        if self.o[cid]["status"] != "NEW": raise Rejected(-2011, "unknown order")
        self.o[cid]["status"] = "CANCELED"

    def query(self, s, cid): return self.o.get(cid)
    def open_orders(self): return {k: o for k, o in self.o.items() if o["status"] == "NEW"}
    def fills(self, s, oid): return next(o["fills"] for o in self.o.values() if o["orderId"] == oid)


def candles(kind):
    """120 flat days, then a final breakout ('entry'), breakdown ('exit') or nothing."""
    def get(symbol, days):
        n = 120
        d = pd.DataFrame(dict(open=100.0, high=101.0, low=99.0, close=[100 + i % 2 * .5 for i in range(n)]),
                         index=pd.date_range("2026-01-01", periods=n, tz="UTC"))
        d["close_t"] = [int(t.timestamp() * 1000) + 86_400_000 - 1 for t in d.index]
        if symbol == "BTCUSDT" and kind == "entry": d.loc[d.index[-1], "close"] = 102.0
        if symbol == "BTCUSDT" and kind == "exit": d.loc[d.index[-1], "close"] = 98.0
        return d
    return get


CLOSE = candles("")("BTCUSDT", 0).close_t.iloc[-1] / 1000 + 0.001


class T(unittest.TestCase):
    def setUp(self):
        self.t = CLOSE + 60
        self.ex, self.st = Fake(), State(":memory:")
        self.bot = self.new()

    def new(self):
        return Bot(self.ex, self.st, now=lambda: self.t, sleep=lambda s: None)

    def step(self, kind="entry", bot=None):
        (bot or self.bot).cache.clear()  # tests change the prices within one day
        return (bot or self.bot).step(candles(kind), lambda s: self.ex.px, ["BTCUSDT", "ETHUSDT"])

    def count(self, side, type_="MARKET"):
        return sum(o["side"] == side and o["type"] == type_ for o in self.ex.o.values())

    def assert_open(self):
        self.assertEqual(self.count("BUY"), 1)
        self.assertIn("BTCUSDT", self.bot.positions)
        self.assertEqual(sum(o["type"] == "STOP_LOSS" and o["status"] == "NEW" for o in self.ex.o.values()), 1)

    def test_entry_is_once_sized_and_protected(self):
        self.step(); self.step(); self.step()
        self.assert_open()
        self.assertAlmostEqual(float(self.bot.cash), 8000, delta=5)
        stop = self.st.orders("purpose='stop'")[0]
        self.assertEqual(stop["stop"], "80.4")  # as low as Binance allows
        self.assertLessEqual(D(stop["qty"]), D(self.bot.positions["BTCUSDT"]["qty"]))

    def test_timeout_after_execution_does_not_buy_twice(self):
        self.ex.fault = {"BUY": ["timeout"], "stop": ["timeout"]}
        self.step(); self.step()
        self.assert_open()

    def test_lost_request_halts_then_recovers_without_buying(self):
        self.ex.fault = {"BUY": ["lost"]}
        with self.assertRaises(Halt): self.step()
        self.t += 120
        self.step(bot=self.new())
        self.assertEqual(self.count("BUY"), 0)

    def test_crash_mid_order_recovers(self):
        self.ex.fault = {"BUY": ["crash"]}
        with self.assertRaises(KeyboardInterrupt): self.step()
        self.bot = self.new()
        self.step()
        self.assert_open()

    def test_crash_mid_stop_recovers(self):
        self.ex.fault = {"stop": ["crash"]}
        with self.assertRaises(KeyboardInterrupt): self.step()
        self.bot = self.new()
        self.step()
        self.assert_open()

    def test_stop_rejected_sells(self):
        self.ex.fault = {"stop": ["reject"] * 3}
        self.step()
        self.assertEqual((self.count("BUY"), self.count("SELL")), (1, 1))
        self.assertEqual(self.bot.positions, {})

    def test_exit_cancels_stop_and_sells(self):
        self.step(); self.back(); self.step("exit")
        self.assertEqual(self.bot.positions, {})
        self.assertEqual(self.count("SELL"), 1)
        self.assertFalse([o for o in self.ex.o.values() if o["status"] == "NEW"])

    def back(self):
        """Pretend the entry was made a few days earlier."""
        pos = self.bot.positions
        pos["BTCUSDT"]["candle"] = "2026-04-20"
        self.st.set("s.positions", pos)

    def test_exit_race_stop_already_filled(self):
        self.step(); self.back()
        real = self.ex.replace
        def race(cid, **p):
            self.ex.px = 79.0
            self.ex.fill(cid)
            return real(cid, **p)
        self.ex.replace = race
        self.step("exit")
        self.assertEqual(self.bot.positions, {})
        self.assertEqual(self.count("SELL"), 0)

    def test_partial_stop_then_exit_sells_only_the_rest(self):
        self.step(); self.back()
        self.ex.fill(self.st.orders("purpose='stop'")[0]["cid"], D("0.5"))
        self.step("exit")
        self.assertEqual(self.bot.positions, {})
        self.assertGreaterEqual(self.ex.bal["BTC"], 0)
        self.assertLess(self.ex.bal["BTC"], D("0.00002"))

    def test_exit_rejected_is_retried(self):
        self.step(); self.back()
        self.ex.fault = {"SELL": ["reject"]}
        self.step("exit")
        self.assertEqual(self.bot.positions, {})

    def test_stop_fill_books_loss(self):
        self.step()
        self.ex.px = 80.0
        self.ex.fill(self.st.orders("purpose='stop'")[0]["cid"])
        eq = self.step("")
        self.assertEqual(self.bot.positions, {})
        self.assertAlmostEqual(eq, 9600, delta=10)

    def test_testnet_reset_starts_new_epoch(self):
        self.step()
        self.ex.o.clear(); self.ex.bal = {"USDT": D(10_000)}
        self.step("")
        self.assertEqual((self.st.get("s.epoch"), self.bot.positions, float(self.bot.cash)), (2, {}, 10_000))

    def test_entry_blocks(self):
        def divergent(): self.ex.price = lambda s: 101.0
        def late(): self.t = CLOSE + 3700
        def killed(): self.st.set("s.killed", True)
        def nostop(): self.ex.rules["BTCUSDT"] = dict(RULE, ok=False)
        for block in (divergent, late, killed, nostop):
            with self.subTest(block.__name__):
                self.setUp(); block(); self.step()
                self.assertEqual(self.count("BUY"), 0)

    def test_internet_drops_mid_order_and_returns(self):
        """The buy goes through, then every request fails for a while."""
        real, down = self.ex.query, [True]
        def query(s, cid):
            if down[0]: raise Unknown("ConnectionError")
            return real(s, cid)
        self.ex.query = query
        self.ex.fault = {"BUY": ["timeout"]}
        seen, passes = [], iter(range(5))
        self.bot.step = lambda: Bot.step(self.bot, candles("entry"), lambda s: self.ex.px, ["BTCUSDT"])
        def go():
            n = next(passes, None)
            self.t += 60
            if n == 3: down[0] = False
            return n is not None
        with mock.patch("bot.bot.publish"):  # do not touch the real dashboard
            loop(self.bot, go, seen.append)
        self.assertEqual(seen, ["offline"] * 3 + ["ok"] * 2)
        self.assert_open()

    def test_stops_after_five_minutes_without_internet(self):
        self.bot.step = mock.Mock(side_effect=Unknown("ConnectionError"))
        def tick_minute():
            self.t += 60
            return True
        with mock.patch("bot.bot.publish"), self.assertRaisesRegex(Halt, "Open the bot again"):
            loop(self.bot, tick_minute)
        self.assertEqual(self.bot.step.call_count, 6)

    def test_test_clock_counts_only_working_time(self):
        t = dict(last=0, active=0, no_net=0, paused=0, ok=0, offline=0)
        clock = [0.0]
        watch = Sleepwatch(lambda: clock[0])
        # The last step but one: a slow check of 400 s, in which the laptop never slept.
        for kind, now, asleep in (("ok", 60, 0), ("ok", 120, 0), ("offline", 200, 0), ("ok", 260, 0),
                                  ("ok", 40_000, 39_700), ("ok", 40_400, 0), ("ok", 40_460, 0)):
            clock[0] += asleep  # the jump the watch sees when the laptop wakes
            watch.look()
            while clock[0] < now:
                clock[0] += 5
                watch.look()
            tick(t, kind, now, watch.take())
        self.assertEqual((t["active"], t["no_net"], t["paused"]), (680, 80, 39_700))
        self.assertEqual(t["active"] + t["no_net"] + t["paused"], 40_460)

    def test_never_unprotected_during_exit_trim_or_stop_move(self):
        """Whatever fails, a held coin has a stop again before the pass ends."""
        for fault in ("cancel only", "timeout"):
            for kind in ("exit", "trim"):
                with self.subTest(fault=fault, kind=kind):
                    self.setUp()
                    self.grow() if kind == "trim" else (self.step(), self.back())
                    self.ex.fault = {"swap": [fault]}
                    self.step("exit" if kind == "exit" else "")
                    if kind == "exit": self.assertEqual(self.bot.positions, {})
                    else: self.assert_open()
                    self.assertEqual(self.bot.unprotected(), [])

    def test_crash_between_shrinking_stop_and_trim_restores_full_stop(self):
        before = self.grow()
        self.ex.fault = {"SELL": ["reject"]}
        real = self.bot.protect
        self.bot.protect = lambda: None  # as if the program died right after the refused sale
        self.step("")
        self.assertLess(D(self.bot.live_stops("BTCUSDT")[0]["qty"]), before)
        self.bot = self.new(); self.step("")
        self.assertEqual(D(self.bot.live_stops("BTCUSDT")[0]["qty"]), floor_step(before, "0.00001"))

    def test_trim_is_decided_on_closing_values_not_intraday(self):
        self.step(); self.back()
        self.st.set("s.cash", "4800")        # 2000 of 6800 at the close = 29%, under the 30% trigger
        self.step("")
        self.st.set("s.cash", "3000")        # equity falls later the same day
        self.step("")
        self.assertEqual(self.count("SELL"), 0)

    def test_one_broken_coin_does_not_block_sales(self):
        self.step(); self.back()
        pos = self.bot.positions
        pos["GONEUSDT"] = dict(qty="5", price=10.0, candle="2026-04-20")  # no longer listed anywhere
        self.st.set("s.positions", pos)
        def price(s):
            if s == "GONEUSDT": raise RuntimeError("HTTP 400")
            return self.ex.px
        self.bot.cache.clear()
        with mock.patch.object(Bot, "members", side_effect=RuntimeError("HTTP 400")):
            self.bot.step(candles("exit"), price)
        self.assertEqual(list(self.bot.positions), ["GONEUSDT"])

    def test_empty_book_on_one_coin_does_not_block_another_buy(self):
        both = lambda s, n: candles("entry")("BTCUSDT", n)
        def price(s):
            if s == "BTCUSDT": raise Rejected(0, "empty testnet order book")
            return self.ex.px
        self.ex.price = price
        self.bot.step(both, lambda s: self.ex.px, ["BTCUSDT", "ETHUSDT"])
        self.assertEqual(list(self.bot.positions), ["ETHUSDT"])

    def test_reset_keeps_kill_switch(self):
        self.step(); self.st.set("s.killed", True)
        self.ex.o.clear(); self.ex.bal = {"USDT": D(10_000)}
        self.step("")
        self.assertTrue(self.st.get("s.killed"))

    def test_offline_message_names_unprotected_coin(self):
        self.step()
        self.st.update(self.bot.live_stops("BTCUSDT")[0]["cid"], applied=1)
        self.bot.step = mock.Mock(side_effect=Unknown("x"))
        def minute():
            self.t += 60
            return True
        with mock.patch("bot.bot.publish"), self.assertRaisesRegex(Halt, "no confirmed stop order for BTC"):
            loop(self.bot, minute)

    def test_kill_switch_trips_and_persists(self):
        self.st.set("s.peak", 15_000)
        self.step()
        self.assertTrue(self.st.get("s.killed"))
        self.assertEqual(self.count("BUY"), 0)

    def test_missing_balance_halts(self):
        self.step(); self.ex.bal["BTC"] = D(0)
        with self.assertRaises(Halt): self.step("")

    def test_stop_filling_during_balance_check_is_not_a_halt(self):
        self.step()
        real, cid = self.ex.balances, self.st.orders("purpose='stop'")[0]["cid"]
        def racing():
            if self.ex.o[cid]["status"] == "NEW": self.ex.fill(cid)
            return real()
        self.ex.balances = racing
        self.step("")
        self.assertEqual(self.bot.positions, {})

    def test_plumbing_ends_flat_and_refuses_overlap(self):
        p = Bot(self.ex, self.st, "p", now=lambda: self.t, sleep=lambda s: None)
        self.assertEqual(p.plumbing(["BTCUSDT", "ETHUSDT"] * 2, 0), 0)
        self.assertEqual(p.positions, {})
        self.assertFalse([o for o in self.ex.o.values() if o["status"] == "NEW"])
        self.step()
        with self.assertRaises(Halt): p.plumbing(["BTCUSDT"], 0)

    def grow(self):
        """Hold a position that has become far too big."""
        self.step(); self.back()
        self.st.set("s.cash", "1000")
        return D(self.bot.positions["BTCUSDT"]["qty"])

    def test_trim_sells_down_once_and_resizes_stop(self):
        before = self.grow()
        self.step(""); self.step(""); self.step("")
        left = D(self.bot.positions["BTCUSDT"]["qty"])
        self.assertAlmostEqual(float(left / before), 0.3, delta=0.01)  # 20% of ~3000 out of ~2000
        self.assertEqual(self.count("SELL"), 1)
        live = [o for o in self.ex.o.values() if o["status"] == "NEW"]
        self.assertEqual([D(o["qty"]) for o in live], [floor_step(left, "0.00001")])

    def test_crash_during_trim_recovers_protected(self):
        self.grow()
        self.ex.fault = {"SELL": ["crash"]}
        with self.assertRaises(KeyboardInterrupt): self.step("")
        self.bot = self.new()
        self.step("")
        self.assertEqual(self.count("SELL"), 1)
        self.assert_open()

    def test_rejected_trim_keeps_position_protected(self):
        self.grow()
        self.ex.fault = {"SELL": ["reject"]}
        self.step("")
        self.assert_open()

    def test_one_coin_with_bad_data_does_not_stop_the_rest(self):
        good = candles("entry")
        def some(s, n):
            if s == "ETHUSDT": raise RuntimeError("missing")
            return good(s, n)
        self.bot.step(some, lambda s: self.ex.px, ["ETHUSDT", "NOPEUSDT", "BTCUSDT"])
        self.assert_open()

    def stop_now(self):
        return float(self.bot.live_stops("BTCUSDT")[0]["stop"])

    def test_stop_accepted_when_average_is_above_fill(self):
        self.ex.avg = 101.0
        self.step()
        self.assert_open()
        self.assertGreater(self.stop_now(), 80.8)

    def test_trim_after_big_rise_keeps_position_and_stop_follows_down(self):
        self.step(); self.back()
        self.assertAlmostEqual(self.stop_now(), 80.4)
        self.ex.px = 200.0
        self.st.set("s.cash", "1000")
        real = self.bot.daily
        def high(s, f):
            x = real(s, f).copy(); x["close"] = 200.0; x["exit"] = False
            return x
        self.bot.daily = high
        self.step("")
        self.assertEqual(self.count("SELL"), 1)          # trimmed, not dumped
        self.assertIn("BTCUSDT", self.bot.positions)
        self.assertAlmostEqual(self.stop_now(), 160.81, delta=0.02)
        for px, want in ((170, 136.69), (171, 136.69), (130, 104.53), (105, 84.43), (101, 81.21), (99, 80.0), (90, 80.0)):
            self.ex.px = float(px)
            self.step("")
            self.assertAlmostEqual(self.stop_now(), want, delta=0.42)
            self.assertGreaterEqual(self.stop_now(), 80.0)
        self.assertEqual(sum(o["status"] == "NEW" for o in self.ex.o.values()), 1)
        self.assertEqual(self.count("SELL"), 1)

    def test_fast_mode_trades_each_four_hour_candle_once(self):
        bot = Bot(self.ex, self.st, "f", now=lambda: self.t, sleep=lambda s: None, fast=True)
        base = candles("entry")("BTCUSDT", 0)
        def four(last_close):
            def get(s, n):
                d = base.copy(); d["close"] = [100 + i % 2 * .5 for i in range(120)]
                if s == "BTCUSDT": d.iloc[-1, d.columns.get_loc("close")] = last_close
                end = self.t // 14400 * 14400
                d.index = pd.to_datetime([end - 14400 * (120 - i) for i in range(120)], unit="s", utc=True)
                d["close_t"] = [int(t.timestamp() * 1000) + 14_399_999 for t in d.index]
                return d
            return get
        go = lambda close: bot.step(four(close), lambda s: self.ex.px, ["BTCUSDT", "ETHUSDT"])
        go(102.0); go(102.0)
        self.assertEqual(self.count("BUY"), 1)
        self.assertAlmostEqual(float(bot.live_stops("BTCUSDT")[0]["stop"]), 100 * (1 - 6 / 102), delta=.02)  # 3 x its usual reach
        with self.assertRaises(Halt): self.bot.others_flat()
        self.t += 14400; go(100.0)
        self.assertIn("BTCUSDT", bot.positions)
        self.t += 14400; go(98.0)
        self.assertEqual(bot.positions, {})
        self.t += 14400; go(102.0)
        self.assertEqual(self.count("BUY"), 2)
        self.assertEqual(len(self.st.get("f.decisions")["judged"]), 4)

    def market(self, seed, n=900, drift=0.0):
        """Made-up 4-hour prices."""
        r = np.random.default_rng(seed)
        close = 100 * np.exp(np.cumsum(r.normal(drift, .012, n)))
        open_ = np.r_[100, close[:-1]]
        d = pd.DataFrame(dict(open=open_, high=np.maximum(open_, close) * (1 + r.uniform(0, .006, n)),
                              low=np.minimum(open_, close) * (1 - r.uniform(0, .006, n)), close=close),
                         index=pd.date_range("2026-01-01", periods=n, freq="4h", tz="UTC"))
        d["close_t"] = [int(t.timestamp() * 1000) + 14_399_999 for t in d.index]
        return d

    def live_run(self, d, first=150):
        """Drives the real bot candle by candle, filling its stops when the price reaches them."""
        bot = Bot(self.ex, self.st, "f", now=lambda: self.t, sleep=lambda s: None, fast=True)
        for i in range(first, len(d)):
            self.t, self.ex.px = d.index[i].timestamp() + 30, float(d.open.iloc[i])
            bot.step(lambda s, n: d.iloc[i - n:i], lambda s: self.ex.px, ["BTCUSDT"])
            for o in bot.live_stops("BTCUSDT"):
                if d.low.iloc[i] <= float(o["stop"]):
                    self.ex.px = float(o["stop"])
                    self.ex.fill(o["cid"])
        return [o for o in self.st.orders("ledger='f'") if float(o["filled"] or 0) or o["status"] == "NEW"]

    def test_live_bot_makes_the_same_trades_as_the_three_year_check(self):
        from research.fast_v2 import coin_trades
        d = self.market(3)
        orders = self.live_run(d)
        buys = [o["candle"] for o in orders if o["purpose"] == "entry"]
        kinds = {o["purpose"] for o in self.st.orders("ledger='f' AND applied=1 AND CAST(filled AS REAL)>0")}
        months = list(d.index.to_period("M").unique().to_timestamp())
        btc = d.close
        expected = coin_trades(d, months, "3ATR", btc > btc.rolling("20D").mean())
        tag = lambda t: (t - pd.Timedelta(hours=4)).strftime("%Y-%m-%dT%H:%M")
        self.assertEqual(buys, [tag(a) for a, *_ in expected if a >= d.index[150]])
        self.assertGreater(len(buys), 5)
        self.assertEqual(kinds, {"entry", "exit", "stop"})  # both ways out were exercised

    def test_replay_agrees_with_the_bot_and_notices_wrong_or_missing_trades(self):
        d = self.market(3)
        self.live_run(d)
        orders = [dict(o) for o in self.st.orders("ledger='f'")]
        decisions = self.st.get("f.decisions")
        with mock.patch("bot.test24.data.candles", lambda *a: d):
            count, bad, cost = replay(orders, decisions)
            self.assertEqual(bad, [])
            self.assertGreater(count, 400)
            self.assertAlmostEqual(sum(cost) / len(cost), 0, delta=1e-3)
            entry = next(o for o in orders if o["purpose"] == "entry")
            self.assertIn("should have bought", replay([o for o in orders if o is not entry], decisions)[1][0])
            entry["candle"] = next(k for k in decisions["judged"] if k > entry["candle"])
            self.assertTrue(any("should not have bought" in x for x in replay(orders, decisions)[1]))

    def test_fast_mode_does_not_buy_while_bitcoin_is_weak(self):
        d = self.market(3)
        up = d.iloc[:-1].copy()
        up.iloc[-1, up.columns.get_loc("close")] = up.high.max() * 1.02  # ETH breaks out
        weak = d.iloc[:-1].copy()
        weak.iloc[-1, weak.columns.get_loc("close")] = weak.close.iloc[-120:].mean() * .9
        self.t = d.index[-1].timestamp() + 30
        for btc, buys in ((weak, 0), (None, 0), (up, 1)):
            bot = Bot(self.ex, self.st, "f", now=lambda: self.t, sleep=lambda s: None, fast=True)
            def get(s, n):
                if s == "BTCUSDT" and btc is None: raise RuntimeError("no data")
                return (btc if s == "BTCUSDT" else up).iloc[-n:]
            bot.step(get, lambda s: self.ex.px, ["ETHUSDT"])
            self.assertEqual(self.count("BUY"), buys)
            self.assertEqual(bot.calm, None if btc is None else btc is up)

    # ---------- faults found in the four-trader review ----------
    def test_buy_without_an_answer_is_reported_as_unprotected(self):
        self.ex.fault = {"BUY": ["timeout"]}
        with mock.patch.object(self.ex, "query", side_effect=Unknown("offline")):
            with self.assertRaises(Unknown): self.step()
        self.assertEqual(self.bot.positions, {})
        self.assertEqual(self.bot.unprotected(), ["BTC"])
        self.step()
        self.assertEqual(self.bot.unprotected(), [])
        self.assert_open()

    def test_stop_without_an_answer_is_reported_as_unprotected(self):
        real = self.ex.query
        def query(s, cid):
            if "-stop-" in cid: raise Unknown("offline")
            return real(s, cid)
        self.ex.fault = {"stop": ["lost"]}
        with mock.patch.object(self.ex, "query", query):
            with self.assertRaises(Unknown): self.step()
        self.assertEqual(self.bot.unprotected(), ["BTC"])

    def test_removed_coin_does_not_freeze_the_others(self):
        self.step(); self.back()
        real, gone = self.ex.query, self.bot.positions["BTCUSDT"]
        def query(s, cid):
            if s == "BTCUSDT": raise Rejected(-1121, "Invalid symbol.")
            return real(s, cid)
        def eth_breakout(s, n):
            return candles("entry" if s == "ETHUSDT" else "exit")("BTCUSDT" if s == "ETHUSDT" else s, n)
        self.ex.query = query
        rest = self.ex.open_orders
        self.ex.open_orders = lambda: {k: o for k, o in rest().items() if o["symbol"] != "BTCUSDT"}
        for bot in (self.bot, self.new()):  # noticed while running, and again after a restart
            self.ex.rules.pop("BTCUSDT") if bot is not self.bot else None
            bot.cache.clear()
            bot.step(eth_breakout, lambda s: self.ex.px, ["BTCUSDT", "ETHUSDT"])
            self.assertEqual(set(bot.positions), {"BTCUSDT", "ETHUSDT"})
            self.assertEqual(bot.positions["BTCUSDT"], gone)
            self.assertTrue(bot.live_stops("ETHUSDT"))
            self.assertFalse(bot.exit("BTCUSDT", "end"))
            self.ex.rules["BTCUSDT"] = RULE

    def test_failing_checks_are_shown_and_then_stop_the_bot(self):
        with mock.patch.object(self.bot, "step", side_effect=Rejected(-2015, "Invalid API-key")), \
                mock.patch("bot.bot.publish") as pub:
            with self.assertRaises(Halt): loop(self.bot, lambda: True)
        self.assertEqual(pub.call_count, c.MAX_FAILED_CHECKS)
        self.assertIn("key", pub.call_args_list[0].kwargs["problem"])
        self.assertIs(pub.call_args.kwargs["running"], False)

    def test_coin_list_trouble_does_not_block_sales(self):
        self.step(); self.back(); self.bot.cache.clear()
        for error in (requests.HTTPError("500"), KeyError("month"), RuntimeError("x")):
            with mock.patch.object(self.bot, "members", side_effect=error):
                self.bot.step(candles("exit"), lambda s: self.ex.px)
            self.assertEqual(self.bot.positions, {})

    def test_history_http_errors_are_not_mistaken_for_no_internet(self):
        from bot import history
        history._local.http = mock.Mock()
        history._local.http.get.return_value = mock.Mock(status_code=404)
        try:
            with self.assertRaises(RuntimeError): history._get("/x")
        finally:
            del history._local.http

    def test_quiet_check_of_many_coins_asks_only_once(self):
        names = [f"C{i}USDT" for i in range(28)]
        self.ex.rules = {n: dict(RULE, base=n[:-4]) for n in names}
        bot = Bot(self.ex, self.st, "f", now=lambda: self.t, sleep=lambda s: None)
        bot.size = lambda vol: 0.03
        go = lambda kind: bot.step(lambda s, n: candles(kind)("BTCUSDT", n), lambda s: self.ex.px, names)
        go("entry")
        self.assertEqual((len(bot.positions), len(bot.unprotected())), (28, 0))
        with mock.patch.object(self.ex, "query", side_effect=AssertionError("asked about one order")), \
                mock.patch.object(self.ex, "open_orders", wraps=self.ex.open_orders) as asked:
            go("entry")
        self.assertEqual(asked.call_count, 1)
        # A stop that filled is missing from the list, so it is looked up and booked, and nothing else changes.
        cid = bot.live_stops("C5USDT")[0]["cid"]
        self.ex.fill(cid)
        go("entry")
        self.assertEqual((len(bot.positions), "C5USDT" in bot.positions), (27, False))
        self.assertEqual(set(bot.prices), set(bot.positions))

    def test_checks_start_every_minute_even_when_slow(self):
        slept, work = [], iter((10, 45, 200))
        def step():
            self.t += next(work)
            return 0.0
        self.bot.step, self.bot.sleep = step, slept.append
        with mock.patch("bot.bot.publish"): loop(self.bot, lambda: len(slept) < 3)
        self.assertEqual(slept, [50, 15, 10])

    def test_only_testnet_url(self):
        self.assertEqual(c.TRADE_URL, "https://testnet.binance.vision")


if __name__ == "__main__":
    unittest.main()
