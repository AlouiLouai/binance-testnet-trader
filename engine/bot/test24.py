"""Unattended behaviour test: the live engine on 5-minute candles, then a pass/fail report."""
import logging
import time
import pandas as pd
from . import config as c, data
from .bot import Bot, loop
from .snapshot import publish
from .strategy import signals

log = logging.getLogger("bot")


def run(ex, st, hours):
    bot = Bot(ex, st, "f", fast=True)
    bot.others_flat()
    t = st.get("f.test")
    if not t or t["done"]:
        bot.reconcile()
        for s in list(bot.positions):
            bot.exit(s, "leftover")
        bot.new_epoch("new test")
        t = dict(start=time.time(), end=time.time() + hours * 3600, done=False, ok=0, error=0, halt=0,
                 last=time.time(), gap=0, starts=0)
    t["starts"] += 1
    log.info("behaviour test until %s UTC; close the window to pause, start again to resume",
             time.strftime("%Y-%m-%d %H:%M", time.gmtime(t["end"])))

    def note(kind):
        t[kind] += 1
        t["gap"] = max(t["gap"], time.time() - t["last"])
        t["last"] = time.time()
        st.set("f.test", t)

    st.set("f.test", t)
    loop(bot, lambda: time.time() < t["end"], note)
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
        "ran to the end": time.time() >= t["end"],
        "at least 95% of passes worked": passes > 0 and t["ok"] / passes >= .95,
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
             f"{(time.time() - t['start']) / 3600:.1f} hours, started {t['starts']} time(s), fake money.", "",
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
              f"| Longest gap between passes | {t['gap'] / 60:.1f} min |", "",
              f"Fake-money result: {pnl:+.2f} USDT. Real fees would have cost a further {turnover * c.FEE:.2f} USDT.",
              "Ignore this figure: 5-minute trading is only used to make the bot act often. It is not the real",
              "strategy, and testnet prices are not real."]
    if not entries:
        lines.append("\nNo buy signal appeared, so buying and selling were not exercised.")
    return "\n".join(lines) + "\n"
