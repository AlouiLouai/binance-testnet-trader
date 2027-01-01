"""Chooses the fast rules on 2024-2025 and checks the choice once on 2026. Plan: docs/FAST_V2_PLAN.md
  python -m research.fast_v2 download | choose | check [year ...]"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import pandas as pd
from bot import config as c
from bot.history import _get, load
from bot.universe import monthly_top, segments

CACHE, CHOICE = c.DATA / "history_15m.pkl", c.DATA / "fast_v2.json"
START, SPLIT, END = (pd.Timestamp(x, tz="UTC") for x in ("2024-01-01", "2026-01-01", "2027-01-01"))
WARM = pd.Timedelta(days=25)
COST, SIZE, N = c.FEE + c.SLIPPAGE, 0.03, 30
RULES = [(tf, stop, flt) for tf in ("15min", "1h", "4h") for stop in ("1%", "3ATR") for flt in (False, True)]


def members():
    """{ticker: months in which it was one of the 30 most traded}"""
    out = {}
    for month, names in monthly_top(segments(load()), N).items():
        if START <= month < END:
            for a in names:
                out.setdefault(a.split("#")[0], []).append(month)
    return out


def fetch(symbol, start, end):
    rows, at, stop = [], int(start.timestamp() * 1000), int(end.timestamp() * 1000) - 1
    while True:
        page = _get("/api/v3/klines", symbol=symbol, interval="15m", startTime=at, endTime=stop, limit=1000)
        rows += page
        if len(page) < 1000:
            break
        at = page[-1][0] + 1
    return pd.DataFrame([[float(x) for x in r[1:5]] for r in rows], columns=["open", "high", "low", "close"],
                        index=pd.to_datetime([r[0] for r in rows], unit="ms", utc=True))


def download():
    m = members()
    m.setdefault("BTCUSDT", [START])
    jobs = {s: (min(t) - WARM, END if s == "BTCUSDT" else min(END, max(t) + pd.Timedelta(days=60))) for s, t in m.items()}
    with ThreadPoolExecutor(8) as pool:
        out = dict(zip(jobs, pool.map(lambda s: fetch(s, *jobs[s]), jobs)))
    pd.to_pickle(out, CACHE)
    print(len(out), "coins,", sum(map(len, out.values())), "candles")


def bars(d, tf):
    return d if tf == "15min" else d.resample(tf).agg(dict(open="first", high="max", low="min", close="last")).dropna()


def coin_trades(d, months, stop_kind, ok):
    """[(buy time, sale time, buy price, sale price)]. Signals at a close act on the next open."""
    o, h, l, cl = (d[x].values for x in ("open", "high", "low", "close"))
    entry = (d.close > d.high.rolling(c.ENTRY_DAYS).max().shift(1)).values
    leave = np.flatnonzero((d.close < d.low.rolling(c.EXIT_DAYS).min().shift(1)).values)
    prev = d.close.shift(1)
    atr = pd.concat([d.high - d.low, (d.high - prev).abs(), (d.low - prev).abs()], axis=1).max(axis=1).rolling(20).mean().values
    member = d.index.strftime("%Y-%m").isin([m.strftime("%Y-%m") for m in months])
    if ok is not None:
        entry = entry & ok.reindex(d.index).fillna(False).values.astype(bool)
    out, free = [], 0
    for i in np.flatnonzero(entry & member):
        b = i + 1  # the candle whose open we buy
        if b < free or b >= len(d):
            continue
        k = np.searchsorted(leave, b)
        x = leave[k] + 1 if k < len(leave) else len(d)
        price = o[b]
        stop = price * .99 if stop_kind == "1%" else max(price - 3 * atr[i], price * .8)
        hit = np.flatnonzero(l[b:x] <= stop)
        if len(hit):
            j = b + hit[0]
            out.append((d.index[b], d.index[j], price, min(stop, o[j]) if j > b else stop))
            free = j + 1
        else:
            j = min(x, len(d) - 1)
            out.append((d.index[b], d.index[j], price, o[x] if x < len(d) else cl[-1]))
            free = x
    return out


def run(rule, data, months, start, end):
    """Every trade opened in the period, and the daily result as a share of the starting balance."""
    tf, stop, flt = rule
    btc = bars(data["BTCUSDT"], tf).close
    ok = btc > btc.rolling(f"{20}D").mean() if flt else None
    days = pd.date_range(start, end, freq="D", inclusive="left")
    total, rows = np.zeros(len(days)), []
    for s, ms in months.items():
        d = bars(data[s], tf)
        if len(d) < 100:
            continue
        closes = d.close.resample("D").last().reindex(days).ffill()
        for a, b, p, q in coin_trades(d, ms, stop, ok):
            if not start <= a < end:
                continue
            if b >= end:  # still open at the end of the period
                b, q = end - pd.Timedelta(seconds=1), float(d.close[d.index < end].iloc[-1])
            rows.append((s, a, b, q / p * (1 - COST) ** 2 - 1))
            i, j = days.get_loc(a.normalize()), days.get_loc(b.normalize())
            worth = np.r_[1.0, closes.values[i:j] / p, q / p * (1 - COST)] - np.r_[0, np.full(j - i + 1, COST)]
            total[i:j + 1] += SIZE * np.diff(worth)
    return pd.DataFrame(rows, columns=["coin", "buy", "sell", "net"]), pd.Series(total, days)


def stats(t, day):
    curve = 1 + day.cumsum()
    win, lose = t.net[t.net > 0], t.net[t.net <= 0]
    return dict(trades=len(t), per_day=len(t) / len(day), won=(t.net > 0).mean(), average=t.net.mean(),
                factor=win.sum() / -lose.sum(), total=day.sum(), worst_drop=(curve / curve.cummax() - 1).min(),
                sharpe=day.mean() / day.std() * 365 ** .5)


def line(name, s):
    return (f"{name:24} {s['trades']:6} {s['per_day']:5.1f}/day won {s['won']:4.0%} avg {s['average']:+.3%} "
            f"factor {s['factor']:.2f} total {s['total']:+7.1%} drop {s['worst_drop']:6.1%} sharpe {s['sharpe']:+.2f}")


def main(mode):
    if mode == "download":
        return download()
    data, months = pd.read_pickle(CACHE), members()
    label = lambda r: f"{r[0]} {r[1]} {'BTC filter' if r[2] else 'always'}"
    if mode == "choose":
        best = None
        for r in RULES:
            s = stats(*run(r, data, months, START, SPLIT))
            print(line(label(r), s), flush=True)
            if s["trades"] >= 300 and (best is None or s["sharpe"] > best[1]):
                best = r, s["sharpe"]
        CHOICE.write_text(json.dumps(best[0]))
        print("chosen:", label(best[0]))
    if mode == "check":
        r = tuple(json.loads(CHOICE.read_text()))
        for year in map(int, sys.argv[2:] or (2024, 2025, 2026)):
            a, b = (pd.Timestamp(f"{y}-01-01", tz="UTC") for y in (year, year + 1))
            b = min(b, max(d.index[-1] for d in data.values()).ceil("D"))
            t, day = run(r, data, months, a, b)
            print(line(f"{year} {label(r)}", stats(t, day)))
            if year == 2026:
                print("  without the best 10 trades:", f"{day.sum() - SIZE * t.net.nlargest(10).sum():+.1%}")
                print("  by quarter:", {str(k): f"{v:+.1%}" for k, v in day.groupby(day.index.quarter).sum().items()})
                rng = np.random.default_rng(1)
                weeks = day.groupby(np.arange(len(day)) // 7).sum().values
                sims = rng.choice(weeks, (10000, len(weeks))).sum(axis=1)
                print("  90% range by reshuffling weeks:", [f"{x:+.1%}" for x in np.quantile(sims, [.05, .95])],
                      f"chance of a loss {np.mean(sims < 0):.0%}")


if __name__ == "__main__":
    main(sys.argv[1])
