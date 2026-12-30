"""Settings. Strategy values were fixed before any backtest was run; do not tune them."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DB = DATA / "bot.sqlite"
KILL_FILE = ROOT / "KILL"  # create this file to block new entries

# Orders can only ever go here. There is deliberately no mainnet trading URL.
TRADE_URL = "https://testnet.binance.vision"
MARKET_DATA_URL = "https://data-api.binance.vision"  # public prices, no keys

SYMBOLS = ("BTCUSDT", "ETHUSDT")
ENTRY_DAYS = 55
EXIT_DAYS = 20
VOL_DAYS = 30
VOL_TARGET = 0.40
MAX_WEIGHT = 0.50
STOP_PCT = 0.20

START_CASH = 10_000.0
KILL_DRAWDOWN = 0.30
ENTRY_WINDOW_S = 3600
MAX_OFFLINE_S = 300  # no connection for this long: stop and let the user reopen it
MAX_FAILED_CHECKS = 10  # this many failed checks in a row: stop instead of failing silently
MAX_DIVERGENCE = 0.005
MAX_ORDERS_PER_DAY = 4  # entries + exits, per coin

FEE = 0.0010
SLIPPAGE = 0.0005


def keys():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("\"'"))
    key = os.environ.get("BINANCE_TESTNET_KEY")
    secret = os.environ.get("BINANCE_TESTNET_SECRET")
    if not key or not secret:
        raise SystemExit("Missing testnet keys: copy .env.example to .env and fill it in.")
    return key, secret
