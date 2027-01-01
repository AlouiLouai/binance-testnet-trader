"""Unattended behaviour test: the live engine with the fast rules, then a pass/fail report."""
import logging
import threading
import time
import pandas as pd
from . import config as c, data
from .bot import Bot, loop
from .snapshot import publish
from .strategy import fast_signals, rising, FAST_BAR, FAST_CANDLES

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


def replay(orders, decisions):
    """Download the real prices again and decide everything a second time, independently of what the bot did.
    Returns the number of decisions compared, the differences, and what buying cost against the real price."""
    judged, blocked = decisions["judged"], decisions["blocked"]
    coins = {s for names in judged.values() for s in names} | {o["symbol"] for o in orders}
    if not coins:
        return 0, [], []
    first = min([*judged, *(o["candle"] for o in orders if o["purpose"] == "entry")])
    n = int((time.time() - pd.Timestamp(first, tz="UTC").timestamp()) // FAST_BAR) + FAST_CANDLES
    sig = {s: fast_signals(data.candles(s, n, FAST_BAR * 1000)) for s in coins | {"BTCUSDT"}}
    for d in sig.values():
        d["buy"] = d.entry & rising(sig["BTCUSDT"]).reindex(d.index).eq(True)
        d["tag"] = d.index.strftime("%Y-%m-%dT%H:%M")
        d["next_open"] = d.open.shift(-1)
    sig = {s: d.set_index("tag") for s, d in sig.items()}
    bought = {(o["symbol"], o["candle"]): o for o in orders if o["purpose"] == "entry"}
    bad, cost, compared = [], [], 0
    for day, names in judged.items():
        for s in names:
            if day in sig[s].index:
                compared += 1
                if sig[s].buy[day] and (s, day) not in bought and f"{s} {day}" not in blocked:
                    bad.append(f"{s} {day}: should have bought")
    for (s, day), o in bought.items():
        d = sig[s]
        if day not in d.index or not d.buy[day]:
            bad.append(f"{s} {day}: should not have bought")
            continue
        if float(o["filled"] or 0) and d.next_open[day] > 0:
            cost.append(float(o["quote"]) / float(o["filled"]) / d.next_open[day] - 1)
        # The sale belonging to this buy must come on the first sell signal, unless the stop or the end came first.
        sale = next((x for x in orders if x["symbol"] == s and x["purpose"] in ("exit", "stop")
                     and x["created"] >= o["created"] and float(x["filled"] or 0)), None)
        signal = d.index[(d.index > day) & d.exit]
        due = signal[0] if len(signal) else None
        if sale and sale["purpose"] == "exit" and sale["candle"] not in ("end", "unprotected"):
            compared += 1
            if due is None or sale["candle"] < due or sale["candle"] > due and due in judged:
                bad.append(f"{s} {sale['candle']}: sold, but the signal was {due}")
        elif due in judged and (not sale or sale["candle"] == "end"):
            bad.append(f"{s} {due}: should have sold")
    return compared, bad, cost


def report(bot, t):
    epoch = bot.st.get("f.epoch")
    orders = bot.st.orders("ledger='f' AND cid LIKE ?", f"f{epoch}-%")
    done = [o for o in orders if float(o["filled"] or 0) > 0]
    of = lambda p: [o for o in done if o["purpose"] == p]
    entries = of("entry")
    per_candle = pd.Series([(o["symbol"], o["candle"]) for o in entries], dtype=object)
    decisions = bot.st.get("f.decisions")
    if not decisions or decisions["epoch"] != epoch:
        decisions = dict(judged={}, blocked={})
    checked, bad, cost = replay([o for o in orders if o["status"] != "NOT_FOUND"], decisions)
    candles = int(t["active"] // FAST_BAR)
    resting = [o for o in bot.ex._send("GET", "/api/v3/openOrders", {}, True)
               if o["clientOrderId"].startswith("f")]
    unprotected = [o for o in done if o["candle"] == "unprotected"]
    passes = t["ok"] + t["error"] + t["halt"]
    checks = {
        "ran to the end": t["active"] >= t["hours"] * 3600,
        "at least 95% of online checks worked": passes > 0 and t["ok"] / passes >= .95,
        "never bought twice on one signal": not per_candle.duplicated().any(),
        f"all {checked} decisions match the replay on real prices": not bad,
        f"decided on {len(decisions['judged'])} candles, at least 80% of {candles}": len(decisions["judged"]) >= .8 * candles,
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
             "**" + ("FAILED" if not all(checks.values()) else "PASSED" if checked else
                       "INCONCLUSIVE: nothing went wrong, but the test was too short to decide anything") + "**", ""]
    lines += [f"- {'PASS' if v else 'FAIL'}: {k}" for k, v in checks.items()]
    if bad:
        lines += [f"  - {x}" for x in bad]
    lines += ["", "| Activity | Count |", "|---|---|",
              f"| Buys | {len(entries)} |", f"| Sales on signal | {len([o for o in of('exit') if o['candle'] != 'end'])} |",
              f"| Stops triggered by Binance | {len(of('stop'))} |", f"| Trims | {len(of('trim'))} |",
              f"| Closed at the end | {len([o for o in of('exit') if o['candle'] == 'end'])} |",
              f"| Orders refused | {len([o for o in orders if o['status'] == 'REJECTED'])} |",
              f"| Passes ok / error / halt | {t['ok']} / {t['error']} / {t['halt']} |",
              f"| Bot closed or laptop asleep | {t['paused'] / 3600:.1f} h |", f"| No internet | {t['no_net'] / 3600:.1f} h |", "",
              f"Fake-money result: {pnl:+.2f} USDT. Real fees would have cost a further {turnover * c.FEE:.2f} USDT.",
              f"Price paid against the real market: {sum(cost) / len(cost):+.2%} on average (the history check assumes +0.05%)."
              if cost else "No buy signal appeared, so the prices paid could not be compared.",
              f"Buys held back by the price check or an order limit: {len(decisions['blocked'])}.", "",
              "This test shows whether the bot does what its rules say. It cannot show whether the rules make money:",
              "three days hold only a few trades. For that, see the three-year check in docs/FAST_V2.md, which the",
              "rules did not pass."]
    return "\n".join(lines) + "\n"
