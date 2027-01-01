"""Closed mainnet daily candles from the public, keyless endpoint."""
import time
import pandas as pd
import requests
from . import config as c

DAY = 86_400_000
_http = requests.Session()  # reuses connections: opening a new one for every price took over a second
_http.mount("https://", requests.adapters.HTTPAdapter(pool_maxsize=16))


def _get(path, **params):
    for attempt in range(3):
        try:
            r = _http.get(c.MARKET_DATA_URL + path, params=params, timeout=10)
            break
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(1)
    if r.status_code != 200:  # Binance answered, so this is not a connection problem
        raise RuntimeError(f"HTTP {r.status_code} for {params.get('symbol', path)}")
    return r.json()


def mainnet_price(symbol):
    return float(_get("/api/v3/ticker/price", symbol=symbol)["price"])


def candles(symbol, days=None, bar=DAY):
    """Closed candles (daily, 4-hour or 5-minute) by UTC open time. days=None: all history."""
    now = _get("/api/v3/time")["serverTime"]
    start = 0 if days is None else (now // bar - days) * bar
    rows = []
    while True:
        page = _get("/api/v3/klines", symbol=symbol, interval={DAY: "1d", 14_400_000: "4h", 300_000: "5m"}[bar], startTime=start, limit=1000)
        rows += page
        if len(page) < 1000:
            break
        start = page[-1][0] + 1
        time.sleep(0.2)
    df = pd.DataFrame([r[:7] for r in rows],
                      columns=["t", "open", "high", "low", "close", "volume", "close_t"])
    df = df[df.close_t < now]
    df = df[(df.t.diff() > 3 * bar).cumsum() == (df.t.diff() > 3 * bar).sum()]  # after a long gap: a new asset
    if df.empty or df.t.duplicated().any():
        raise RuntimeError(f"{symbol}: no candles or duplicate candles")
    if now - df.close_t.iloc[-1] > bar + 60_000:
        raise RuntimeError(f"{symbol}: stale candles")
    df.index = pd.to_datetime(df.t, unit="ms", utc=True)
    df[["open", "high", "low", "close", "volume"]] = df[["open", "high", "low", "close", "volume"]].astype(float)
    return df
