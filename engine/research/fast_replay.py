"""How the fast 5-minute mode would have done on recent real prices, coin by coin. Not used for tuning."""
import sys
import time
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import pandas as pd
from bot import config as c, data
from bot.strategy import signals
from bot.universe import current_top


def trades(symbol, days):
    d = signals(data.candles(symbol, days * 288 + 60, 300_000), per_year=365 * 288).iloc[60:]
    o, l, en, ex, out = d.open.values, d.low.values, d.entry.values, d.exit.values, []
    entry = None
    for i in range(1, len(d)):
        if entry and ex[i - 1]:
            out.append((d.index[i], o[i] / entry - 1))
            entry = None
        elif not entry and en[i - 1]:
            entry = o[i]
        if entry and l[i] <= entry * .99:
            out.append((d.index[i], min(entry * .99, o[i]) / entry - 1))
            entry = None
    return symbol, out, d.close.iloc[-1] / d.open.iloc[0] - 1


if __name__ == "__main__":
    days = int(sys.argv[1])
    coins = current_top(time.strftime("%Y-%m-01", time.gmtime()), 30)
    with ThreadPoolExecutor(6) as pool:
        res = list(pool.map(lambda s: trades(s, days), coins))
    r = pd.Series([x for _, t, _ in res for _, x in t])
    cost = 2 * (c.FEE + c.SLIPPAGE)
    print(f"{days} days, {len(coins)} coins, {len(r)} trades, {len(r) / days:.0f} a day")
    print(f"average trade: before costs {r.mean():+.3%}, fees only {r.mean() - 2 * c.FEE:+.3%}, "
          f"fees and slippage {r.mean() - cost:+.3%}")
    print(f"won before costs {(r > 0).mean():.0%}, after costs {(r > cost).mean():.0%}; "
          f"coins profitable after costs {sum(np.mean([x for _, x in t] or [0]) > cost for _, t, _ in res)} of {len(res)}")
    print(f"3% of the balance per trade, whole period: before costs {r.sum() * .03:+.1%}, "
          f"after costs {(r - cost).sum() * .03:+.1%}; average coin itself {np.mean([m for *_, m in res]):+.1%}")
