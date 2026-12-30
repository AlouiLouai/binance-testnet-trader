"""Pure signal logic, shared by the backtest and the live bot."""
import numpy as np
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
