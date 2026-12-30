"""What the dashboard shows: written to data/snapshot.json, and optionally sent to free Upstash storage
so a hosted dashboard can read it. Contains no keys. A failure here never affects trading."""
import json
import logging
import os
import time
import requests
from . import config as c, data

log = logging.getLogger("bot")
FILE = c.DATA / "snapshot.json"


def trades(st, ledger, price):
    """One row per buy, with everything sold from it."""
    rows, now = [], {}
    orders = st.orders("ledger=? AND cid LIKE ? AND applied=1 AND CAST(filled AS REAL)>0", ledger,
                       f"{ledger}{st.get(ledger + '.epoch')}-%")
    held = st.get(ledger + ".positions", {})
    for o in sorted(orders, key=lambda o: o["finished"] or o["created"]):
        s, quote, when = o["symbol"], float(o["quote"]), o["finished"] or o["created"]
        if o["purpose"] == "entry":
            now[s] = dict(coin=s.removesuffix("USDT"), bought=quote, sold=0.0, opened=when, closed=None, why=None)
            rows.append(now[s])
        elif s in now:
            now[s]["sold"] += quote
            now[s]["closed"] = when
            now[s]["why"] = {"stop": "Stop", "trim": "Trim"}.get(o["purpose"]) or \
                {"end": "Test end", "unprotected": "No stop"}.get(o["candle"], "Signal")
    for s, row in now.items():
        value = 0.0
        if s in held:
            value = float(held[s]["qty"]) * price(s)
            stop = st.orders("ledger=? AND symbol=? AND purpose='stop' AND applied=0", ledger, s)
            row.update(closed=None, why=None, value=value, stop=float(stop[0]["stop"]) if stop else None,
                       entry=held[s]["price"], price=price(s))
    for r in rows:
        r["result"] = r["sold"] + r.get("value", 0.0) - r["bought"]
    return rows[::-1]


def build(st, active=None, cache=None, running=False, price=data.mainnet_price):
    known = {}

    def px(s):
        if s not in known:
            known[s] = price(s)
        return known[s]

    out = dict(updated=time.time(), running=running, active=active, modes={})
    for ledger, name in (("s", "Strategy"), ("f", "Test")):
        if st.get(ledger + ".cash") is None:
            continue
        rows, cash = trades(st, ledger, px), float(st.get(ledger + ".cash"))
        test = st.get("f.test") if ledger == "f" else None
        out["modes"][ledger] = dict(
            name=name, start=c.START_CASH, cash=cash, balance=cash + sum(r.get("value", 0.0) for r in rows),
            killed=bool(st.get(ledger + ".killed")), trades=rows, ends=test and test["end"], watch=[])
    if active and cache:
        held = st.get(active + ".positions", {})
        for s, d in cache.items():
            level, close = float(d.high.iloc[-c.ENTRY_DAYS:].max()), float(d.close.iloc[-1])
            out["modes"][active]["watch"].append(dict(coin=s.removesuffix("USDT"), price=close, buy_above=level,
                                                      gap=level / close - 1, held=s in held))
        out["modes"][active]["watch"].sort(key=lambda w: w["gap"])
    return out


def publish(bot, running=True):
    try:
        text = json.dumps(build(bot.st, bot.ledger, bot.cache, running))
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, FILE)
        url, token = os.environ.get("UPSTASH_REDIS_REST_URL"), os.environ.get("UPSTASH_REDIS_REST_TOKEN")
        if url and token:
            r = requests.post(url.rstrip("/") + "/set/bot-snapshot", data=text.encode(), timeout=5,
                              headers={"Authorization": "Bearer " + token})
            if r.status_code != 200:
                log.warning("dashboard upload refused: HTTP %s", r.status_code)
    except Exception as e:
        log.warning("dashboard not updated: %s", type(e).__name__)
