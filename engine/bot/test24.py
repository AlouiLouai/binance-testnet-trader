"""Unattended behaviour test: the live engine on 5-minute candles, then a pass/fail report."""
import logging
import threading
import time
import pandas as pd
from . import config as c, data
from .bot import Bot, loop
from .snapshot import publish
from .strategy import signals

log = logging.getLogger("bot")


class Sleepwatch:
    """Seconds the laptop slept. Looks at the clock every 5 seconds; a jump means nothing was running.
    A slow check is not a jump, so it is not mistaken for sleep."""
    def __init__(self, now=time.time):
        self.now, self.last, self.lost, self.lock = now, now(), 0, threading.Lock()

    def look(self):
        with self.lock:
            now = self.now()
            if now - self.last > 60:
                self.lost += now - self.last
            self.last = now

    def take(self):
        self.look()
        with self.lock:
            lost, self.lost = self.lost, 0
            return lost

    def start(self):
        def forever():
            while True:
                time.sleep(5)
                self.look()
        threading.Thread(target=forever, daemon=True).start()
        return self


def tick(t, kind, now, asleep=0):
    """Only time with the bot really working counts; time asleep and offline is set apart."""
    dt = max(0, now - t["last"])
    asleep = min(asleep, dt)
    t["paused"] += asleep
    t["no_net" if kind == "offline" else "active"] += dt - asleep
    t[kind] += 1
    t["last"] = now


def run(ex, st, hours, new=False):
    bot = Bot(ex, st, "f", fast=True)
    bot.others_flat()
    t = st.get("f.test")
    if new or not t or t["done"]:
        bot.reconcile()
        for s in list(bot.positions):
            bot.exit(s, "leftover")
        bot.new_epoch("new test")
        t = dict(start=time.time(), hours=hours, done=False, ok=0, error=0, halt=0, offline=0,
                 last=time.time(), active=0, no_net=0, paused=0, starts=0)
    t["paused"] += max(0, time.time() - t["last"])  # since the bot last ran
    t["last"] = time.time()
    t["starts"] += 1
    watch = Sleepwatch().start()
    log.info("behaviour test: %.1f of %g working hours done; open the same file again if it stops",
             t["active"] / 3600, t["hours"])

    def note(kind):
        tick(t, kind, time.time(), watch.take())
        st.set("f.test", t)

    st.set("f.test", t)
    loop(bot, lambda: t["active"] < t["hours"] * 3600, note)
    bot.reconcile()
    for s in list(bot.positions):
        bot.exit(s, "end")
    text = report(bot, t)
    path = c.DATA / f"report-{time.strftime('%Y%m%d-%H%M', time.gmtime(t['start']))}.md"
    path.write_text(text, encoding="utf-8")
    t["done"] = True
    st.set("f.test", t)
    publish(bot, running=False)
    print("\n" + text + f"\nSaved to {path}")


def wrong_signals(orders, start):
    """Re-download prices and re-check every buy and signal sale against the written rules."""
    bad, checked = [], 0
    n = int((time.time() - start) // 300) + 130
    for s in {o["symbol"] for o in orders}:
        d = signals(data.candles(s, n, 300_000), per_year=365 * 288)
        d.index = d.index.strftime("%Y-%m-%dT%H:%M")
        for o in orders:
            if o["symbol"] == s and o["candle"] in d.index:
                checked += 1
                upto = d.loc[:o["candle"]]
                held = [x["candle"] for x in orders if x["symbol"] == s and x["purpose"] == "entry"
                        and x["created"] < o["created"]]
                good = upto.entry.iloc[-1] if o["purpose"] == "entry" else \
                    bool(held) and upto[upto.index > held[-1]].exit.any()
                if not good:
                    bad.append(o["cid"])
    return checked, bad


def report(bot, t):
    epoch = bot.st.get("f.epoch")
    orders = bot.st.orders("ledger='f' AND cid LIKE ?", f"f{epoch}-%")
    done = [o for o in orders if float(o["filled"] or 0) > 0]
    of = lambda p: [o for o in done if o["purpose"] == p]
    entries = of("entry")
    per_candle = pd.Series([(o["symbol"], o["candle"]) for o in entries], dtype=object)
    checked, bad = wrong_signals([o for o in done if o["purpose"] in ("entry", "exit")], t["start"])
    resting = [o for o in bot.ex._send("GET", "/api/v3/openOrders", {}, True)
               if o["clientOrderId"].startswith("f")]
    unprotected = [o for o in done if o["candle"] == "unprotected"]
    passes = t["ok"] + t["error"] + t["halt"]
    checks = {
        "ran to the end": t["active"] >= t["hours"] * 3600,
        "at least 95% of online checks worked": passes > 0 and t["ok"] / passes >= .95,
        "never bought twice on one signal": not per_candle.duplicated().any(),
        f"all {checked} buys and sales followed the rules": not bad,
        "every holding got its stop order": not unprotected,
        "finished holding nothing": not bot.positions,
        "no orders left on Binance": not resting,
        "no halts": t["halt"] == 0,
    }
    turnover = sum(float(o["quote"]) for o in done)
    pnl = float(bot.cash) - c.START_CASH
    lines = ["# Bot behaviour test", "",
             f"{time.strftime('%Y-%m-%d %H:%M', time.gmtime(t['start']))} UTC, "
             f"{t['active'] / 3600:.1f} working hours, started {t['starts']} time(s), fake money.", "",
             "**" + ("FAILED" if not all(checks.values()) else "PASSED" if entries else
                       "INCONCLUSIVE: nothing went wrong, but the bot had no reason to trade") + "**", ""]
    lines += [f"- {'PASS' if v else 'FAIL'}: {k}" for k, v in checks.items()]
    if bad:
        lines.append(f"  - broke the rules: {', '.join(bad)}")
    lines += ["", "| Activity | Count |", "|---|---|",
              f"| Buys | {len(entries)} |", f"| Sales on signal | {len([o for o in of('exit') if o['candle'] != 'end'])} |",
              f"| Stops triggered by Binance | {len(of('stop'))} |", f"| Trims | {len(of('trim'))} |",
              f"| Closed at the end | {len([o for o in of('exit') if o['candle'] == 'end'])} |",
              f"| Orders refused | {len([o for o in orders if o['status'] == 'REJECTED'])} |",
              f"| Passes ok / error / halt | {t['ok']} / {t['error']} / {t['halt']} |",
              f"| Bot closed or laptop asleep | {t['paused'] / 3600:.1f} h |", f"| No internet | {t['no_net'] / 3600:.1f} h |", "",
              f"Fake-money result: {pnl:+.2f} USDT. Real fees would have cost a further {turnover * c.FEE:.2f} USDT.",
              "Ignore this figure: 5-minute trading is only used to make the bot act often. It is not the real",
              "strategy, and testnet prices are not real."]
    if not entries:
        lines.append("\nNo buy signal appeared, so buying and selling were not exercised.")
    return "\n".join(lines) + "\n"
