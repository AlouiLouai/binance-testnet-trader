"""Point-in-time coin list. Exclusions are by asset type and were fixed before any v2 results."""
import re
import pandas as pd

TOP_N, VOLUME_DAYS, MIN_HISTORY, MAX_GAP = 10, 90, 120, 3

STABLE_FIAT = set("""TUSD PAX USDC USDS USDSB USDSOLD BUSD SUSD USDP UST USTC DAI FDUSD USDE USD1 RLUSD XUSD
 BFUSD RWUSD U EUR GBP AUD BKRW AEUR EURI KGST""".split())
GOLD_WRAPPED = set("PAXG XAUT WBTC WBETH BETH BNSOL".split())
LEVERAGED = re.compile(r"^(|BTC|ETH|EOS|XRP|BNB|ADA|LINK|XTZ|TRX|DOT|LTC|UNI|SXP|FIL|YFI|BCH|AAVE|SUSHI|XLM|1INCH)"
                       r"(UP|DOWN|BULL|BEAR)$")
# Tokenised stocks are the company ticker plus "B"; these are the ordinary coins that also end in B.
CRYPTO_B = set("BNB ARB SHIB CKB DGB AMB MOB TRB VIB BB YB".split())


def allowed(symbol):
    base = symbol.removesuffix("USDT")
    return not (base in STABLE_FIAT or base in GOLD_WRAPPED or LEVERAGED.match(base)
                or (base.endswith("B") and base not in CRYPTO_B))


def segments(history):
    """Split each ticker at gaps over MAX_GAP days: after one it is treated as a different asset."""
    out = {}
    for s, d in history.items():
        part = (d.index.to_series().diff().dt.days > MAX_GAP).cumsum()
        for n, g in d.groupby(part):
            out[s if n == 0 else f"{s}#{n + 1}"] = g
    return out


def monthly_top(segs, n=TOP_N):
    """{month start: [assets]}, each list using only data before that month."""
    vol = {}
    for a, d in segs.items():
        if allowed(a.split("#")[0]) and len(d) >= MIN_HISTORY:
            v = d.quote_volume.rolling(VOLUME_DAYS, min_periods=VOLUME_DAYS).median()
            vol[a] = v[(d.index - d.index[0]).days >= MIN_HISTORY - 1]
    vol = pd.DataFrame(vol)
    vol = vol.reindex(pd.date_range(vol.index[0], vol.index[-1], freq="D"))
    ends = vol[(vol.index + pd.Timedelta(days=1)).day == 1]
    return {t + pd.Timedelta(days=1): list(r.dropna().nlargest(n).index) for t, r in ends.iterrows()
            if r.notna().any()}


def current_top(month, n=TOP_N):
    """Live version for one month start ('YYYY-MM-01'), from pairs trading on mainnet now."""
    from concurrent.futures import ThreadPoolExecutor
    from .history import _get
    end = pd.Timestamp(month, tz="UTC")
    names = [s["symbol"] for s in _get("/api/v3/exchangeInfo")["symbols"]
             if s["quoteAsset"] == "USDT" and s["status"] == "TRADING" and allowed(s["symbol"])]

    def fetch(s):
        rows = _get("/api/v3/klines", symbol=s, interval="1d", limit=200,
                    startTime=int((end - pd.Timedelta(days=150)).timestamp() * 1000),
                    endTime=int(end.timestamp() * 1000) - 1)
        return pd.DataFrame(dict(quote_volume=[float(r[7]) for r in rows]),
                            index=pd.to_datetime([r[0] for r in rows], unit="ms", utc=True))
    with ThreadPoolExecutor(8) as pool:
        hist = {s: d for s, d in zip(names, pool.map(fetch, names)) if len(d)}
    # Only the latest unbroken stretch counts: a returning ticker is a new asset.
    latest = {a.split("#")[0]: d for a, d in segments(hist).items()}
    return monthly_top(latest, n)[end]
