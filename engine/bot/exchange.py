"""Minimal signed client for the Binance SPOT TESTNET. It cannot reach mainnet trading."""
import hashlib
import hmac
import time
from decimal import Decimal, ROUND_DOWN
from urllib.parse import urlencode
import requests
from . import config as c


class Rejected(Exception):
    """Binance definitively refused the request."""
    def __init__(self, code, msg):
        super().__init__(f"{code}: {msg}")
        self.code = code


class Unknown(Exception):
    """The request may or may not have been executed."""


def floor_step(value, step):
    step = Decimal(str(step))
    return (Decimal(str(value)) / step).to_integral_value(ROUND_DOWN) * step


def plain(d):
    return format(d.normalize(), "f")


class Exchange:
    def __init__(self, key, secret):
        self.secret = secret.encode()
        self.http = requests.Session()
        self.http.headers["X-MBX-APIKEY"] = key
        self.offset = 0
        self.sync_time()
        self.rules = {}
        for s in self._send("GET", "/api/v3/exchangeInfo")["symbols"]:
            if s["quoteAsset"] == "USDT":
                f = {x["filterType"]: x for x in s["filters"]}
                lot, market = f["LOT_SIZE"], f.get("MARKET_LOT_SIZE", {})
                band = f.get("PERCENT_PRICE_BY_SIDE") or f.get("PERCENT_PRICE") or {}
                self.rules[s["symbol"]] = dict(
                    base=s["baseAsset"], quote=s["quoteAsset"], tick=f["PRICE_FILTER"]["tickSize"],
                    step=max(Decimal(lot["stepSize"]), Decimal(market.get("stepSize", "0"))),
                    min_qty=max(Decimal(lot["minQty"]), Decimal(market.get("minQty", "0"))),
                    min_notional=Decimal(f.get("NOTIONAL", f.get("MIN_NOTIONAL"))["minNotional"]),
                    ask_down=float(band.get("askMultiplierDown") or band.get("multiplierDown") or 0),
                    ok=s["status"] == "TRADING" and "STOP_LOSS" in s["orderTypes"])

    def sync_time(self):
        self.offset = self._send("GET", "/api/v3/time")["serverTime"] - int(time.time() * 1000)

    def _send(self, method, path, params=None, signed=False):
        for attempt in range(4):
            p = dict(params or {})
            if signed:
                p.update(recvWindow=5000, timestamp=int(time.time() * 1000) + self.offset)
                query = urlencode(p)
                query += "&signature=" + hmac.new(self.secret, query.encode(), hashlib.sha256).hexdigest()
            else:
                query = urlencode(p)
            try:
                r = self.http.request(method, f"{c.TRADE_URL}{path}?{query}", timeout=10)
                body = r.json()
            except (requests.RequestException, ValueError) as e:
                # "from None" keeps the signed URL out of tracebacks and logs.
                if method == "GET" and attempt < 3:
                    time.sleep(2 ** attempt)
                    continue
                raise Unknown(type(e).__name__) from None
            if r.status_code == 200:
                return body
            code, msg = body.get("code"), body.get("msg")
            if r.status_code in (418, 429):  # refused before reaching the matching engine
                wait = int(r.headers.get("Retry-After", 10))
                if wait > 60 or attempt == 3:
                    raise Rejected(code, f"rate limited, retry after {wait}s")
                time.sleep(wait)
            elif code == -1021 and attempt < 3:  # refused: clock drift
                self.sync_time()
            elif r.status_code >= 500 or code in (-1006, -1007):
                if method == "GET" and attempt < 3:
                    time.sleep(2 ** attempt)
                    continue
                raise Unknown(f"{r.status_code} {code}")
            else:
                raise Rejected(code, msg)
        raise Unknown("retries exhausted")

    def price(self, symbol):
        t = self._send("GET", "/api/v3/ticker/bookTicker", dict(symbol=symbol))
        bid, ask = float(t["bidPrice"]), float(t["askPrice"])
        if bid <= 0 or ask <= 0:
            raise Rejected(0, f"{symbol}: empty testnet order book")
        return (bid + ask) / 2

    def lowest_stop(self, symbol):
        """Lowest sell stop Binance accepts now (a share of the 5-minute average), plus a 0.5% margin."""
        avg = self._send("GET", "/api/v3/avgPrice", dict(symbol=symbol))["price"]
        return float(avg) * self.rules[symbol]["ask_down"] * 1.005

    def balances(self):
        a = self._send("GET", "/api/v3/account", dict(omitZeroBalances="true"), True)
        return {b["asset"]: Decimal(b["free"]) + Decimal(b["locked"]) for b in a["balances"]}

    def order(self, **params):
        return self._send("POST", "/api/v3/order", params, True)

    def replace(self, old_cid, **params):
        """Cancel a stop and place its successor in one request. If the cancel fails, nothing is placed."""
        r = self._send("POST", "/api/v3/order/cancelReplace",
                       dict(params, cancelReplaceMode="STOP_ON_FAILURE", cancelOrigClientOrderId=old_cid), True)
        return r["newOrderResponse"]

    def cancel(self, symbol, cid):
        return self._send("DELETE", "/api/v3/order", dict(symbol=symbol, origClientOrderId=cid), True)

    def query(self, symbol, cid):
        """Order state, or None if Binance does not know the order."""
        try:
            return self._send("GET", "/api/v3/order", dict(symbol=symbol, origClientOrderId=cid), True)
        except Rejected as e:
            if e.code == -2013:
                return None
            raise

    def open_orders(self):
        """Every resting order on the account in one request, by our own order id."""
        return {o["clientOrderId"]: o for o in self._send("GET", "/api/v3/openOrders", {}, True)}

    def fills(self, symbol, order_id):
        return self._send("GET", "/api/v3/myTrades", dict(symbol=symbol, orderId=order_id), True)
