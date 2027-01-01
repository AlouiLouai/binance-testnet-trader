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


def short(x):
    """Eight significant digits are plenty for a screen and keep the upload small."""
    if isinstance(x, float):
        return float(f"{x:.8g}") if abs(x) < 1e8 else round(x)
    if isinstance(x, dict):
        return {k: short(v) for k, v in x.items()}
    return [short(v) for v in x] if isinstance(x, list) else x


def remember(st, ledger, net, market):
    """The curve on the dashboard: [time, bot after fees, market], both as a share of the start."""
    epoch, h = st.get(ledger + ".epoch"), st.get(ledger + ".history")
    if not h or h["epoch"] != epoch:
        h = dict(epoch=epoch, every=60, points=[])
    now = time.time()
    h["recent"] = [*h.get("recent", []), [round(now), round(net, 6), round(market, 6)]][-180:]  # about 3 hours, unthinned
    if not h["points"] or now - h["points"][-1][0] >= h["every"] * 0.9:
        h["points"].append([round(now), round(net, 6), round(market, 6)])
        if len(h["points"]) > 300:  # thin out: half the points, twice as far apart
            h.update(points=h["points"][::-2][::-1], every=h["every"] * 2)
    st.set(ledger + ".history", h)


def build(st, active=None, cache=None, running=False, price=data.mainnet_price, problem=None,
          bar=86400, calm=None):
    known = {}

    def px(s):
        if s not in known:
            known[s] = price(s)
        return known[s]

    out = dict(updated=time.time(), running=running, active=active, problem=problem or None,
               bar=bar, calm=calm, modes={})  # calm=False: fast mode is not buying because Bitcoin is weak
    for ledger, name in (("s", "Strategy"), ("f", "Test")):
        if st.get(ledger + ".cash") is None:
            continue
        rows, cash = trades(st, ledger, px), float(st.get(ledger + ".cash"))
        balance = cash + sum(r.get("value", 0.0) for r in rows)
        # The testnet charges nothing; on real Binance every buy and sale costs 0.10%, open coins included.
        fees = c.FEE * sum(r["bought"] + r["sold"] + r.get("value", 0.0) for r in rows)
        market = st.get(ledger + ".market")
        if active == ledger and cache:
            last = {s: float(d.close.iloc[-1]) for s, d in cache.items()}
            if not market or market["epoch"] != st.get(ledger + ".epoch"):
                market = dict(epoch=st.get(ledger + ".epoch"), start=last, since=time.time())
            both = [last[s] / p - 1 for s, p in market["start"].items() if s in last]
            market["change"] = sum(both) / len(both) if both else 0.0  # equal amounts of every coin, just held
            st.set(ledger + ".market", market)
            remember(st, ledger, (balance - fees) / c.START_CASH - 1, market["change"])
        curve = st.get(ledger + ".history")
        curve = curve if curve and curve["epoch"] == st.get(ledger + ".epoch") else {}
        test = st.get("f.test") if ledger == "f" else None
        out["modes"][ledger] = dict(
            name=name, start=c.START_CASH, cash=cash, balance=balance, fees=fees,
            market=market["change"] if market and market["epoch"] == st.get(ledger + ".epoch") else None,
            killed=bool(st.get(ledger + ".killed")), trades=rows, watch=[],
            history=curve.get("points", []), recent=curve.get("recent", []),
            test=dict(hours=test["hours"], done=test["active"] / 3600, ok=test["ok"], failed=test["error"] + test["halt"],
                      offline=test["no_net"], off=test["paused"]) if test else None)
        if active == ledger and cache:
            for r in rows:
                if not r["closed"] and r["coin"] + "USDT" in cache:
                    r["spark"] = cache[r["coin"] + "USDT"].close.iloc[-48:].tolist()
    if active and cache:
        held = st.get(active + ".positions", {})
        for s, d in cache.items():
            level, close = float(d.high.iloc[-c.ENTRY_DAYS:].max()), float(d.close.iloc[-1])
            out["modes"][active]["watch"].append(dict(coin=s.removesuffix("USDT"), price=close, buy_above=level,
                                                      gap=level / close - 1, held=s in held))
        out["modes"][active]["watch"].sort(key=lambda w: w["gap"])
    return out


def publish(bot, running=True, problem=None):
    try:
        text = json.dumps(short(build(bot.st, bot.ledger, bot.cache, running, problem=problem, bar=bot.bar, calm=bot.calm,
                                      price=lambda s: bot.prices.get(s) or data.mainnet_price(s))), separators=(",", ":"))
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
