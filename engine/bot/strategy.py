"""Pure signal logic, shared by the backtest and the live bot."""
import numpy as np
import pandas as pd
from . import config as c


def signals(df, entry_days=c.ENTRY_DAYS, exit_days=c.EXIT_DAYS, per_year=365):
    """df: closed daily candles. Row t uses only data up to the close of t."""
    out = df.copy()
    out["entry"] = df.close > df.high.rolling(entry_days).max().shift(1)
    out["exit"] = df.close < df.low.rolling(exit_days).min().shift(1)
    out["vol"] = np.log(df.close).diff().rolling(c.VOL_DAYS).std() * np.sqrt(per_year)
    return out


def weight(vol):
    """Fraction of total equity for one coin."""
    if not np.isfinite(vol) or vol <= 0:
        return 0.0
    return c.MAX_WEIGHT * min(1.0, c.VOL_TARGET / vol)


def weight_v2(vol):
    """v2: smaller positions for a basket of coins."""
    if not np.isfinite(vol) or vol <= 0:
        return 0.0
    return min(0.20, 0.05 / vol)


TRIM_AT = 1.5  # sell down to target above this multiple of the current target weight


# Fast mode v2 (docs/FAST_V2.md), chosen on 2024-2025 prices.
FAST_BAR = 4 * 3600
FAST_CANDLES = 130  # enough for the 20-day average


def fast_signals(df, per_year=365 * 86400 / FAST_BAR):
    """The same entry and exit on 4-hour candles, plus a stop distance that follows how much the coin moves."""
    out = signals(df, per_year=per_year)
    prev = df.close.shift(1)
    reach = pd.concat([df.high - df.low, (df.high - prev).abs(), (df.low - prev).abs()], axis=1).max(axis=1)
    out["stop_gap"] = 3 * reach.rolling(20).mean()
    return out


def rising(btc):
    """True where BTC closed above its 20-day average. Only then may fast mode buy."""
    return btc.close > btc.close.rolling("20D").mean()
