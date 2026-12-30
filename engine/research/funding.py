"""Download futures funding rates and daily prices for every coin v2's universe ever used."""
import time
import pandas as pd
import requests
from bot import config as c
from bot.history import load
from bot.universe import monthly_top, segments

CACHE = c.DATA / "funding.pkl"
URL = "https://fapi.binance.com"
http = requests.Session()


def get(path, **p):
    for attempt in range(8):
        try:
            r = http.get(URL + path, params=p, timeout=20)
        except requests.RequestException:
            time.sleep(2 ** attempt)
            continue
        if r.status_code in (418, 429):
            time.sleep(int(r.headers.get("Retry-After", 60)))
            continue
        return r.json() if r.status_code == 200 else []
    raise RuntimeError(path)


def pages(path, key, limit, **p):
    rows, start = [], 1_560_000_000_000
    while True:
        page = get(path, startTime=start, limit=limit, **p)
        rows += page
        if len(page) < limit:
            return rows
        start = key(page[-1]) + 1


def download():
    if CACHE.exists():
        return pd.read_pickle(CACHE)
    part = CACHE.with_suffix(".part")  # progress, so an interrupted download can resume
    out = pd.read_pickle(part) if part.exists() else {}
    names = sorted({a.split("#")[0] for l in monthly_top(segments(load())).values() for a in l})
    for s in names:
        if s in out:
            continue
        for perp in (s, "1000" + s):
            k = pages("/fapi/v1/klines", lambda r: r[0], 1000, symbol=perp, interval="1d")
            if k:
                break
        f = pages("/fapi/v1/fundingRate", lambda r: r["fundingTime"], 1000, symbol=perp) if k else []
        print(s, perp if k else "NO PERP", len(k), len(f), flush=True)
        if not k or not f:
            out[s] = None
            continue
        px = pd.DataFrame([[float(x) for x in r[1:5]] for r in k], columns=["open", "high", "low", "close"],
                          index=pd.to_datetime([r[0] for r in k], unit="ms", utc=True))
        t = pd.to_datetime([r["fundingTime"] - 60_000 for r in f], unit="ms", utc=True)  # 00:00 -> day before
        px["funding"] = pd.Series([float(r["fundingRate"]) for r in f], t).groupby(t.floor("D")).sum()
        out[s] = px
        pd.to_pickle(out, part)
        time.sleep(0.3)
    out = {s: d for s, d in out.items() if d is not None}
    pd.to_pickle(out, CACHE)
    return out


if __name__ == "__main__":
    download()
