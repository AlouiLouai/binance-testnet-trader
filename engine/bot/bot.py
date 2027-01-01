"""Testnet bot.
  python -m bot.bot check                    keys, clock, filters, balances (sends no orders)
  python -m bot.bot plumbing [--coins ...]   one tiny buy/stop/sell cycle per coin, P&L ignored
  python -m bot.bot run                      the strategy, checked every minute
  python -m bot.bot test24 [--hours N]       fast rules on 4-hour prices and 30 coins, then a report
                                             (add --new to drop an unfinished test and start again)
  python -m bot.bot auto                     resumes an unfinished test24, otherwise run (used at Windows start)
  python -m bot.bot status | reset-kill
"""
import argparse
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import pandas as pd
import requests
from . import config as c, data
from .exchange import Exchange, Rejected, Unknown, floor_step, plain
from .state import State
from .strategy import fast_signals, rising, signals, weight_v2, FAST_BAR, FAST_CANDLES, TRIM_AT
from .universe import current_top
from .snapshot import publish

log = logging.getLogger("bot")
FINAL = {"FILLED", "CANCELED", "EXPIRED", "EXPIRED_IN_MATCH", "REJECTED", "NOT_FOUND"}


class Halt(Exception):
    """State cannot be proven. Stop and let a human look; never guess."""


class Bot:
    def __init__(self, ex, state, ledger="s", now=time.time, sleep=time.sleep, fast=False):
        self.fast = fast
        self.bar = FAST_BAR if fast else 86400
        self.window = 900 if fast else c.ENTRY_WINDOW_S
        self.calm = None  # fast mode: may it buy now? None until BTC's prices are in
        self.coins = 30 if fast else 10
        self.size = (lambda vol: min(0.03, weight_v2(vol))) if fast else weight_v2  # small, so all 30 fit
        self.max_orders = 12 if fast else c.MAX_ORDERS_PER_DAY
        self.ex, self.st, self.ledger, self.now, self.sleep = ex, state, ledger, now, sleep
        self.cache, self.prices = {}, {}
        if self.st.get(self.k("cash")) is None:
            self.new_epoch("first start")

    def tag(self, t):
        return t.strftime("%Y-%m-%d" if self.bar == 86400 else "%Y-%m-%dT%H:%M")

    def k(self, name):
        return f"{self.ledger}.{name}"

    def new_epoch(self, why, killed=False):
        epoch = self.st.get(self.k("epoch"), 0) + 1

        def tx():
            for o in self.st.orders("ledger=? AND applied=0", self.ledger):
                self.st.update(o["cid"], status="NOT_FOUND", applied=1)
            for name, v in dict(epoch=epoch, cash=str(c.START_CASH), positions={}, peak=c.START_CASH,
                                killed=killed).items():
                self.st.set(self.k(name), v)
        self.st.atomically(tx)
        log.warning("new ledger epoch %d: %s", epoch, why)

    @property
    def cash(self):
        return Decimal(self.st.get(self.k("cash")))

    @property
    def positions(self):
        return self.st.get(self.k("positions"))

    # ---------- orders ----------
    def send(self, symbol, purpose, candle, qty, stop=None, instead_of=None):
        """Place an order; with instead_of, swap it for that resting stop in a single request."""
        n = len(self.st.orders("ledger=? AND symbol=?", self.ledger, symbol))
        cid = f"{self.ledger}{self.st.get(self.k('epoch'))}-{symbol}-{purpose}-{n}"
        self.st.add(cid=cid, ledger=self.ledger, symbol=symbol, purpose=purpose, candle=candle,
                    qty=plain(qty), stop=stop and plain(stop), created=self.now(), status="INTENT")
        p = dict(symbol=symbol, side="BUY" if purpose == "entry" else "SELL", quantity=plain(qty),
                 newClientOrderId=cid, type="STOP_LOSS" if purpose == "stop" else "MARKET")
        if stop:
            p["stopPrice"] = plain(stop)
        log.info("send %s %s qty=%s stop=%s", cid, p["type"], p["quantity"], p.get("stopPrice"))
        try:
            r = self.ex.replace(instead_of["cid"], **p) if instead_of else self.ex.order(**p)
            self.st.update(cid, order_id=r["orderId"], status=r.get("status", "NEW"))
        except Rejected as e:
            log.error("%s rejected: %s", cid, e)
            self.st.update(cid, status="REJECTED", applied=1)
            if instead_of:
                self.reconcile(symbol)  # the old stop may have filled or been cancelled
            return False
        except Unknown as e:
            log.warning("%s result unknown (%s); querying, not resending", cid, e)
        self.reconcile(symbol)
        return True

    def reconcile(self, symbol=None):
        """Bring open orders up to date (one coin's, or all) and apply finished ones once."""
        todo = [o for o in self.st.orders("ledger=? AND applied=0", self.ledger) if symbol in (None, o["symbol"])]
        # Orders still resting are all in one list. Only those missing from it need a question of their own.
        resting = self.ex.open_orders() if len(todo) > 1 and not symbol else {}
        for o in todo:
            if o["symbol"] not in self.ex.rules:
                continue  # removed from the exchange; protect() reports it
            try:
                r = resting.get(o["cid"]) or self.ex.query(o["symbol"], o["cid"])
                for _ in range(5):
                    if r is not None:
                        break
                    self.sleep(2)
                    r = self.ex.query(o["symbol"], o["cid"])
            except Rejected as e:
                if not self.removed(o["symbol"], e):
                    raise
                continue
            if r is None:
                if o["order_id"]:
                    return self.new_epoch(f"acknowledged order {o['cid']} vanished: testnet was reset",
                                          killed=self.st.get(self.k("killed")))
                # recvWindow is 5s, so an old request that is still absent can never execute.
                if self.now() - o["created"] < 60:
                    raise Halt(f"{o['cid']}: cannot tell if it was accepted; restart in a minute")
                self.st.update(o["cid"], status="NOT_FOUND", applied=1)
                continue
            self.st.update(o["cid"], order_id=r["orderId"], status=r["status"], filled=r["executedQty"])
            if r["status"] in FINAL:
                self.apply(o, r)

    def removed(self, symbol, e):
        """True if Binance no longer knows this coin. From then on it is left out, so the others carry on."""
        if e.code != -1121:
            return False
        self.ex.rules.pop(symbol, None)
        log.critical("%s was removed from the testnet; carrying on without it", symbol)
        return True

    def apply(self, o, r):
        executed = Decimal(r["executedQty"])
        fills = []
        for _ in range(5):
            fills = self.ex.fills(o["symbol"], r["orderId"]) if executed else []
            if sum(Decimal(f["qty"]) for f in fills) == executed:
                break
            self.sleep(1)
        else:
            raise Halt(f"{o['cid']}: fills do not add up to the executed quantity")
        rule = self.ex.rules[o["symbol"]]
        base = quote = Decimal(0)
        for f in fills:
            base += Decimal(f["qty"])
            quote += Decimal(f["quoteQty"])
        fee = lambda asset: sum((Decimal(f["commission"]) for f in fills if f["commissionAsset"] == asset), Decimal(0))
        buy = o["purpose"] == "entry"

        def tx():
            pos, cash = self.positions, self.cash
            if executed and buy:
                price = float(quote / base)
                pos[o["symbol"]] = dict(qty=str(base - fee(rule["base"])), price=price, candle=o["candle"],
                                        cost=str(quote + fee(rule["quote"])))
                cash -= quote + fee(rule["quote"])
            elif executed:
                p = pos[o["symbol"]]
                left = Decimal(p["qty"]) - base
                cash += quote - fee(rule["quote"])
                if left < rule["min_qty"] or left * quote / base < rule["min_notional"]:
                    pos.pop(o["symbol"])  # flat; anything left is unsellable dust
                else:
                    p["qty"] = str(left)
            self.st.set(self.k("positions"), pos)
            self.st.set(self.k("cash"), str(cash))
            self.st.update(o["cid"], applied=1, filled=str(base), quote=str(quote), finished=self.now())
        self.st.atomically(tx)
        log.info("done %s %s filled=%s quote=%s cash=%s", o["cid"], r["status"], base, quote, self.cash)

    def live_stops(self, symbol):
        return self.st.orders("ledger=? AND symbol=? AND purpose='stop' AND applied=0", self.ledger, symbol)

    def stop_pct(self, symbol):
        """Share below the buy price. In fast mode each buy has its own, fixed just before buying."""
        return self.st.get(self.k("risk." + symbol), c.STOP_PCT) if self.fast else c.STOP_PCT

    def stop_price(self, symbol, entry):
        """The planned distance below entry, or the lowest price Binance allows if that is higher."""
        tick = Decimal(self.ex.rules[symbol]["tick"])
        lowest = floor_step(self.ex.lowest_stop(symbol), tick) + tick
        return max(floor_step(entry * (1 - self.stop_pct(symbol)), tick), lowest)

    def protect(self):
        """Every position has a resting stop, or is sold.

        A stop that had to be placed above its intended level is moved down once Binance allows it.
        If the bot is off, the stop is therefore tighter than intended, never looser."""
        for s, p in self.positions.items():
            self.guard(s, self.protect_one, s, p)

    def protect_one(self, s, p):
        rule, live = self.ex.rules.get(s), self.live_stops(s)
        if not rule:
            log.critical("%s: the testnet no longer lists this coin; it cannot be sold or protected", s)
            return
        qty = floor_step(p["qty"], rule["step"])
        if live:
            now = float(live[0]["stop"])
            if Decimal(live[0]["filled"] or 0):
                return
            short = Decimal(live[0]["qty"]) < qty
            too_high = now > p["price"] * (1 - self.stop_pct(s)) * 1.01
            if not short and not (too_high and float(self.stop_price(s, p["price"])) <= now * 0.99):
                return
            if self.send(s, "stop", p["candle"], qty, self.stop_price(s, p["price"]), live[0]) \
                    or self.live_stops(s) or s not in self.positions:
                return
        for _ in range(3):
            if self.send(s, "stop", p["candle"], qty, self.stop_price(s, p["price"])):
                return
            self.sleep(3)
        log.critical("%s: could not place a stop; selling", s)
        self.exit(s, "unprotected")

    def unprotected(self):
        """Coins that may be held without a confirmed stop: a buy whose answer never came counts too."""
        unsure = [o["symbol"] for o in self.st.orders("ledger=? AND purpose='entry' AND applied=0", self.ledger)]
        sure = {s for s in self.positions if any(o["order_id"] for o in self.live_stops(s))}
        return [s.removesuffix("USDT") for s in dict.fromkeys([*self.positions, *unsure]) if s not in sure]

    def exit(self, symbol, candle):
        # Swap the stop for a sale in one request. If the stop filled first, Binance refuses the swap.
        for _ in range(3):
            self.reconcile(symbol)
            if symbol in self.positions and symbol not in self.ex.rules:
                log.critical("%s: the testnet no longer lists this coin; it cannot be sold", symbol)
                return False
            p, live = self.positions.get(symbol), self.live_stops(symbol)
            if p is None:
                return True
            left = Decimal(p["qty"]) - sum(Decimal(o["filled"] or 0) for o in live)
            self.send(symbol, "exit", candle, floor_step(left, self.ex.rules[symbol]["step"]),
                      instead_of=live[0] if live else None)
            if symbol not in self.positions:
                return True
            self.sleep(2)
        log.critical("%s: exit incomplete; will retry on the next pass", symbol)
        return False

    def check_balances(self):
        for last_try in (False, True):
            have, short = self.ex.balances(), None
            for s, p in self.positions.items():
                if s not in self.ex.rules:
                    continue
                sold = sum(Decimal(o["filled"] or 0) for o in self.live_stops(s))  # partly filled stop
                if have.get(self.ex.rules[s]["base"], Decimal(0)) + sold < Decimal(p["qty"]):
                    short = s
            if not short:
                return
            if last_try:
                raise Halt(f"{short}: account holds less than the ledger says")
            self.reconcile()  # a stop may have filled between the two reads

    # ---------- strategy (docs/STRATEGY_V2.md) ----------
    def members(self):
        """This month's coin list, worked out once and remembered."""
        month = time.strftime("%Y-%m-01", time.gmtime(self.now()))
        saved = self.st.get(self.k("coins"))
        if not saved or saved["month"] != month or len(saved["coins"]) != self.coins:
            log.info("choosing the coins for %s ...", month)
            saved = dict(month=month, coins=current_top(month, self.coins))
            self.st.set(self.k("coins"), saved)
            log.info("coins: %s", " ".join(saved["coins"]))
        return saved["coins"]

    def daily(self, symbol, candles):
        """Signals up to the last closed candle, fetched once per candle. None if not available."""
        latest = self.tag(pd.Timestamp((self.now() // self.bar - 1) * self.bar, unit="s", tz="UTC"))
        sig = self.cache.get(symbol)
        if sig is None or self.tag(sig.index[-1]) != latest:
            try:
                sig = fast_signals(candles(symbol, FAST_CANDLES)) if self.fast else signals(candles(symbol, 120))
            except Exception as e:
                log.error("%s: no usable candles (%s: %s)", symbol, type(e).__name__, e)
                return None
            if self.tag(sig.index[-1]) != latest:
                log.warning("%s: the last candle is not ready", symbol)
                return None
            self.cache[symbol] = sig
        return sig

    def signals_for(self, names, candles):
        with ThreadPoolExecutor(8) as pool:
            found = zip(names, pool.map(lambda s: self.daily(s, candles), names))
            return {s: x for s, x in found if x is not None}

    def step(self, candles=None, price=None, members=None):
        candles = candles or (lambda s, n: data.candles(s, n, self.bar * 1000))
        price = price or data.mainnet_price
        self.reconcile()
        self.check_balances()
        self.protect()
        # Sales come first, so nothing about choosing coins or buying can hold them up.
        sig = self.signals_for(list(self.positions), candles)
        for s, p in self.positions.items():
            if s in sig and s in self.ex.rules:
                since = sig[s][[self.tag(t) > p["candle"] for t in sig[s].index]]
                if since.exit.any():  # also catches exits missed while the bot was off
                    self.guard(s, self.exit, s, self.tag(sig[s].index[-1]))

        try:
            coins = members or self.members()
        except Exception as e:
            log.error("coin list unavailable (%s: %s); not buying", type(e).__name__, e)
            coins = []
        sig |= self.signals_for([s for s in coins if s not in sig], candles)

        if self.fast:
            btc = sig["BTCUSDT"] if "BTCUSDT" in sig else self.daily("BTCUSDT", candles)
            self.calm = None if btc is None else bool(rising(btc).iloc[-1])

        held = self.positions
        with ThreadPoolExecutor(8) as pool:
            px = dict(zip(held, pool.map(lambda s: self.guard(s, price, s), held)))
        px = {s: px[s] or (float(sig[s].close.iloc[-1]) if s in sig else p["price"]) for s, p in held.items()}
        self.prices = px  # for the dashboard, so that it need not ask again
        equity = float(self.cash) + sum(float(p["qty"]) * px[s] for s, p in held.items())
        peak = max(self.st.get(self.k("peak")), equity)
        self.st.set(self.k("peak"), peak)
        if equity < peak * (1 - c.KILL_DRAWDOWN) and not self.st.get(self.k("killed")):
            self.st.set(self.k("killed"), True)
            log.critical("KILL SWITCH: equity %.2f is 30%% below peak %.2f; entries stopped", equity, peak)

        at_close = float(self.cash) + sum(
            float(p["qty"]) * (float(sig[s].close.iloc[-1]) if s in sig else px[s]) for s, p in held.items())
        for s, p in held.items():
            if s in sig and s in self.ex.rules and not self.fast:  # fast mode lets its winners grow
                self.guard(s, self.trim, s, float(p["qty"]), sig[s], px[s], equity, at_close)

        wanted, judged, blocked = {}, {}, {}
        for s in coins:
            if s not in sig or s in held:
                continue
            last, day = sig[s].iloc[-1], self.tag(sig[s].index[-1])
            age = self.now() - (last.close_t + 1) / 1000
            tried = self.st.orders("ledger=? AND symbol=? AND purpose='entry' AND candle=?", self.ledger, s, day)
            if tried or not 0 <= age < self.window or self.fast and self.calm is None:
                continue
            judged.setdefault(day, []).append(s)
            if not last.entry or self.fast and not self.calm:
                continue
            blocked[f"{s} {day}"] = True  # until the buy below goes ahead
            if self.st.get(self.k("killed")) or c.KILL_FILE.exists():
                log.warning("%s entry blocked: kill switch", s)
            elif not self.ex.rules.get(s, {}).get("ok"):
                log.warning("%s entry blocked: not tradable on testnet or no STOP_LOSS support", s)
            elif len(self.st.orders("ledger=? AND symbol=? AND purpose!='stop' AND created>?",
                                    self.ledger, s, self.now() - 86400)) >= self.max_orders:
                log.warning("%s entry blocked: daily order limit", s)
            else:
                t = self.guard(s, lambda: self.fair_price(s, price(s)))
                if t:
                    if self.fast:
                        self.st.set(self.k("risk." + s), min(c.STOP_PCT, float(last.stop_gap) / float(last.close)))
                    wanted[s] = (day, t, equity * self.size(last.vol))
                    del blocked[f"{s} {day}"]
        if self.fast and judged:
            self.remember_decisions(judged, blocked)
        total = sum(w[2] for w in wanted.values())
        scale = min(1, float(self.cash) * 0.995 / total) if total else 0  # room for fees and slippage
        for s, (day, t, spend) in wanted.items():
            self.enter(s, day, spend * scale / t, t)
        return equity

    def remember_decisions(self, judged, blocked):
        """Which coins were judged on which candle, so that the test report can replay every decision."""
        d, epoch = self.st.get(self.k("decisions")), self.st.get(self.k("epoch"))
        if not d or d["epoch"] != epoch:
            d = dict(epoch=epoch, judged={}, blocked={})
        for day, names in judged.items():
            d["judged"][day] = sorted({*d["judged"].get(day, []), *names})
        d["blocked"] |= blocked
        self.st.set(self.k("decisions"), d)

    def guard(self, symbol, fn, *args):
        """One coin's trouble must not stop the others. Connection failures and halts still pass through."""
        try:
            return fn(*args)
        except (Rejected, RuntimeError) as e:
            if isinstance(e, Rejected):
                self.removed(symbol, e)
            log.error("%s skipped this time: %s", symbol, e)

    def fair_price(self, symbol, real):
        """Testnet price, or None if it is too far from the real one."""
        t = self.ex.price(symbol)
        if abs(t / real - 1) > c.MAX_DIVERGENCE:
            log.warning("%s blocked: testnet %s vs real %s", symbol, t, real)
            return None
        return t

    def trim(self, symbol, qty, sig, real, equity, at_close):
        """Sell an oversized position down to target. Decided once per candle, on closing values."""
        last, day, key = sig.iloc[-1], self.tag(sig.index[-1]), self.k("trim." + symbol)
        target, step = self.size(last.vol), self.ex.rules[symbol]["step"]
        if self.st.get(key) == day:
            return
        cut = floor_step(max(0, qty - target * equity / real), step)
        if not target or qty * last.close <= TRIM_AT * target * at_close or float(cut) * real < 10 \
                or (qty - float(cut)) * real < 10:
            self.st.set(key, day)
            return
        if not self.fair_price(symbol, real):
            return  # look again on the next pass
        self.st.set(key, day)
        live = self.live_stops(symbol)
        keep = floor_step(self.positions[symbol]["qty"], step) - cut
        # First shrink the stop to what stays, then sell the rest: what stays is always protected.
        if live and self.send(symbol, "stop", day, keep, self.stop_price(symbol, self.positions[symbol]["price"]),
                              live[0]) and self.live_stops(symbol):
            self.send(symbol, "trim", day, cut)
        self.protect()

    def enter(self, symbol, candle, qty, price):
        rule = self.ex.rules[symbol]
        qty = floor_step(qty, rule["step"])
        if qty < rule["min_qty"] or float(qty) * price < max(10, float(rule["min_notional"]) * 1.5):
            log.warning("%s entry skipped: order too small", symbol)
            return
        self.send(symbol, "entry", candle, qty)
        self.protect()

    def others_flat(self):
        """Modes share one account, so only one may hold anything."""
        for other in {"s", "p", "f"} - {self.ledger}:
            if self.st.get(f"{other}.positions", {}) or self.st.orders("ledger=? AND applied=0", other):
                raise Halt(f"another mode ({other}) still has an open position or order")

    # ---------- plumbing ----------
    def plumbing(self, coins, hold):
        self.others_flat()
        self.reconcile()
        for s in list(self.positions):
            self.exit(s, "recovery")
        bad = 0
        for i, s in enumerate(coins):
            px = self.ex.price(s)
            self.enter(s, f"cycle{i}", 50 / px, px)
            bought, protected = s in self.positions, len(self.live_stops(s)) == 1
            self.sleep(hold)
            self.reconcile()
            self.check_balances()
            flat = self.exit(s, f"cycle{i}") and not self.live_stops(s)
            ok = bought and protected and flat
            bad += not ok
            log.info("cycle %d %s: bought=%s stop_resting=%s flat=%s -> %s", i + 1, s, bought, protected,
                     flat, "PASS" if ok else "FAIL")
        return bad


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("mode", choices=["check", "plumbing", "run", "test24", "auto", "status", "reset-kill"])
    a.add_argument("--coins", nargs="+", default=["BTC", "ETH", "SOL"])
    a.add_argument("--hours", type=float, default=72, help="length of test24")
    a.add_argument("--new", action="store_true", help="test24: start again")
    a.add_argument("--hold", type=int, default=10, help="seconds to hold in plumbing mode")
    a = a.parse_args()
    c.DATA.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(c.DATA / "bot.log", encoding="utf-8")])
    st = State(c.DB)
    if a.mode == "status":
        show(Exchange(*c.keys()), st)
        return
    if a.mode == "reset-kill":
        st.set("s.killed", False)
        st.set("s.peak", 0)
        print("kill switch reset; peak restarts from current equity")
        return
    # One process at a time: the OS releases this lock even after a crash.
    lock = open(c.DATA / "bot.lock", "w")
    try:
        if os.name == "nt":
            import ctypes, msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)  # no idle sleep while running
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise SystemExit("another copy of the bot is already running")
    keys = c.keys()
    ex = Exchange(*keys)
    if a.mode == "check":
        bal = ex.balances()
        print("keys OK, clock offset", ex.offset, "ms, USDT", bal.get("USDT"))
        for s in Bot(ex, st).members():
            r = ex.rules.get(s)
            print(s, "testnet", r and ex.price(s), "real", data.mainnet_price(s), "tradable:", bool(r and r["ok"]))
        return
    if a.mode == "plumbing":
        bad = Bot(ex, st, "p").plumbing([x.upper() + "USDT" for x in a.coins], a.hold)
        raise SystemExit(f"{bad} cycle(s) FAILED" if bad else 0)
    unfinished = not (st.get("f.test") or {"done": True})["done"]
    if a.mode == "test24" or a.mode == "auto" and unfinished:
        from .test24 import run
        run(ex, st, a.hours, a.new)
        return
    log.info("strategy running on TESTNET (no demonstrated edge); Ctrl+C to stop")
    bot = Bot(ex, st)
    bot.others_flat()
    loop(bot, lambda: True)


def show(ex, st):
    """Read-only view; safe while the bot is running."""
    clock = lambda t: time.strftime("%d %b %H:%M", time.localtime(t))
    bal = ex.balances()
    print("\nBINANCE TESTNET ACCOUNT (fake money)")
    for x in dict.fromkeys(["USDT", *(s[:-4] for s in c.SYMBOLS),
                            *(s[:-4] for l in "sf" for s in st.get(l + ".positions", {}))]):
        print(f"  {x:6} {bal.get(x, Decimal(0)):,.6f}")
    for ledger, title in (("f", "TEST"), ("s", "MAIN STRATEGY")):
        if st.get(ledger + ".cash") is None:
            continue
        cash, pos = float(st.get(ledger + ".cash")), st.get(ledger + ".positions")
        value = {s: float(p["qty"]) * ex.price(s) for s, p in pos.items()}
        total = cash + sum(value.values())
        print(f"\n{title}\n  total {total:,.2f} USDT ({total - c.START_CASH:+,.2f} since start), of which cash {cash:,.2f}")
        test = st.get("f.test")
        if ledger == "f" and test:
            print(f"  started {clock(test['start'])}, " + ("finished" if test["done"] else f"{test['active'] / 3600:.1f} of {test['hours']:g} hours done")
                  + f", last check {clock(test['last'])}; checks ok {test['ok']}, offline {test.get('offline', 0)}, errors {test['error']}, halts {test['halt']}")
        for s, p in pos.items():
            print(f"  holding {s[:-4]:6} worth {value[s]:9,.2f} USDT ({ex.price(s) / p['price'] - 1:+.2%} since bought)")
        if not pos:
            print("  holding nothing")
        orders = st.orders("ledger=? AND cid LIKE ? AND CAST(filled AS REAL)>0 AND applied=1", ledger,
                           f"{ledger}{st.get(ledger + '.epoch')}-%")
        words = dict(entry="BOUGHT", exit="SOLD", stop="STOP SOLD", trim="TRIMMED")
        print(f"  trades: {len(orders)}" + (", latest 15:" if len(orders) > 15 else ""))
        for o in orders[-15:]:
            f, q = float(o["filled"]), float(o["quote"])
            print(f"    {clock(o['finished'] or o['created'])}  {words[o['purpose']]:9} {o['symbol'][:-4]:6} {q:9,.2f} USDT at {q / f:.6g}")
        if st.get(ledger + ".killed"):
            print("  KILL SWITCH ON: not buying")


def loop(bot, keep_going, note=lambda kind: None):
    halts, failed, offline = 0, 0, None
    while keep_going():
        problem, began = None, bot.now()
        try:
            log.info("equity %.2f positions %s", bot.step(), list(bot.positions))
            halts, failed, offline = 0, 0, None
            note("ok")
            bare = bot.unprotected()
            problem = bare and "No stop order: " + ", ".join(bare)
        except Halt as e:  # nothing is sent while in doubt; most doubts clear up within a minute
            halts += 1
            note("halt")
            log.critical("HALT %d/5: %s", halts, e)
            problem = "The bot is unsure about an order and has paused trading"
            if halts == 5:
                publish(bot, running=False, problem="The bot stopped: it could not confirm an order")
                raise
        except (Unknown, requests.RequestException) as e:  # stops on Binance still protect
            note("offline")
            log.warning("no connection (%s)", e if isinstance(e, Unknown) else type(e).__name__)
            problem = "No connection to Binance"
            offline = offline or bot.now()
            if bot.now() - offline >= c.MAX_OFFLINE_S:
                bare = bot.unprotected()
                raise Halt("no internet for 5 minutes. " + (
                    f"WARNING: no confirmed stop order for {', '.join(bare)}. " if bare else
                    "Stop orders stay on Binance. ") + "Open the bot again when the internet is back") from None
        except Exception as e:
            note("error")
            log.error("pass failed: %s: %s", type(e).__name__, e)
            failed += 1
            problem = "Binance refuses the bot's key" if getattr(e, "code", 0) in (-1022, -2014, -2015) \
                else "The bot's checks are failing"  # the page is public: no error details there
            if failed == c.MAX_FAILED_CHECKS:
                publish(bot, running=False, problem=problem + ", so it stopped")
                raise Halt(f"{failed} checks failed in a row, the last one with: {e}. "
                           "Stop orders already on Binance stay there") from None
        publish(bot, problem=problem)
        bot.sleep(min(60, max(10, 60 - (bot.now() - began))))  # a check every minute, however long each one takes


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        if type(e).__name__ == "Halt":
            log.critical("STOPPED: %s", e)
        elif isinstance(e, requests.RequestException) or type(e).__name__ == "Unknown":
            log.critical("STOPPED: no connection to Binance. Open the bot again when the internet is back")
        else:
            raise
        raise SystemExit(1)
