"""Download daily history for every USDT pair Binance ever listed, delisted ones included."""
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
import requests
from . import config as c

CACHE = c.DATA / "history.pkl"
_local = threading.local()


def _get(path, **params):
    if not hasattr(_local, "http"):
        _local.http = requests.Session()
    for attempt in range(6):
        try:
            r = _local.http.get(c.MARKET_DATA_URL + path, params=params, timeout=20)
        except requests.RequestException:
            time.sleep(2 ** attempt)
            continue
        if r.status_code in (418, 429):
            wait = int(r.headers.get("Retry-After", 30))
            if wait > 60:
                raise RuntimeError(f"{path}: rate limited for {wait}s")
            time.sleep(wait)
            continue
        if r.status_code != 200:  # Binance answered, so this is not a connection problem
            raise RuntimeError(f"HTTP {r.status_code} for {params.get('symbol', path)}")
        return r.json()
    raise RuntimeError(f"{path} {params}: no answer")


def one(symbol, now):
    rows, start = [], 0
    while True:
        page = _get("/api/v3/klines", symbol=symbol, interval="1d", startTime=start, limit=1000)
        rows += page
        if len(page) < 1000:
            break
        start = page[-1][0] + 1
    rows = [r for r in rows if r[6] < now]
    df = pd.DataFrame([[r[0], *map(float, (r[1], r[2], r[3], r[4], r[7]))] for r in rows],
                      columns=["t", "open", "high", "low", "close", "quote_volume"])
    df.index = pd.to_datetime(df.pop("t"), unit="ms", utc=True)
    return df


def load():
    if CACHE.exists():
        return pd.read_pickle(CACHE)
    now = _get("/api/v3/time")["serverTime"]
    names = [s["symbol"] for s in _get("/api/v3/exchangeInfo")["symbols"] if s["quoteAsset"] == "USDT"]
    with ThreadPoolExecutor(8) as pool:
        out = dict(zip(names, pool.map(lambda s: one(s, now), names)))
    out = {s: d for s, d in out.items() if len(d)}
    c.DATA.mkdir(exist_ok=True)
    pd.to_pickle(out, CACHE)
    return out
