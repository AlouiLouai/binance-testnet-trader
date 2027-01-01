# Fast mode v2: plan, written before any result was seen (2027-01-01)

Two days live showed three weaknesses: fees took about two thirds of the gross profit, trades closed within
3 hours nearly all lost, and results depended on the whole market rising.

**Candidates** (12, nothing else): candles of 15 minutes, 1 hour or 4 hours x stop of 1% or 3 x ATR(20)
x always buying, or buying only while BTC closes above its 20-day average.
Entry (55-candle high) and exit (20-candle low) stay as they were.

**Data:** real Binance prices, the 30 most traded coins of each month as known at that time, delisted coins
included. Cost 0.15% per buy or sale (fee 0.10%, slippage 0.05%). 3% of the starting balance per trade.

**Choice:** on 2024-2025 only. Highest Sharpe ratio after costs among rules with at least 300 trades.

**Check:** the chosen rule is run once on 2026. It passes if, after costs, it made money in 2026, and also
in both 2024 and 2025. If it fails, it may still be used on the testnet, but must not be called profitable.

---

# Result (added after the runs)

**Choice, 2024-2025.** Total is the sum of results on a fixed 3% stake, as a share of the starting balance.

| Candles | Stop | Buys | Trades a day | Total after costs | Sharpe |
|---|---|---|---|---|---|
| 15 min | 1% | always | 26.3 | -177.0% | -4.14 |
| 15 min | 1% | BTC filter | 15.9 | -90.8% | -2.65 |
| 15 min | 3 ATR | always | 21.0 | -138.9% | -2.56 |
| 15 min | 3 ATR | BTC filter | 12.7 | -70.9% | -1.67 |
| 1 hour | 1% | always | 8.0 | -24.6% | -0.65 |
| 1 hour | 1% | BTC filter | 5.7 | -5.2% | -0.15 |
| 1 hour | 3 ATR | always | 5.0 | -16.6% | -0.28 |
| 1 hour | 3 ATR | BTC filter | 3.6 | +10.0% | +0.20 |
| 4 hours | 1% | always | 2.5 | +5.2% | +0.19 |
| 4 hours | 1% | BTC filter | 2.2 | +6.8% | +0.26 |
| 4 hours | 3 ATR | always | 1.2 | +19.5% | +0.33 |
| **4 hours** | **3 ATR** | **BTC filter** | **1.1** | **+24.2%** | **+0.43** |

**Check of the chosen rule**

| Year | Trades | Won | Total after costs | Worst drop |
|---|---|---|---|---|
| 2024 | 411 | 33% | +36.6% | -18.5% |
| 2025 | 391 | 26% | -12.3% | -23.0% |
| 2026 (not used in the choice) | 326 | 30% | +1.2% | -25.1% |

**It failed the plan: 2025 lost money.** 2026 was about break-even, and -11.4% without its best 10 trades.
It is much better than the old 5-minute rules, which lost to fees, but it must not be called profitable.
2026 has now been looked at, so it cannot serve as an unseen check for another rule.

# The 3-day test

The history above answers "does the rule make money?" as well as it can be answered. Three days cannot add to
that: they hold about 3 trades, and nearly one time in five none at all, even while Bitcoin is rising.
They can show whether the live bot does what the history check assumed:

- Every 4 hours it decides on each coin it does not hold: about 540 decisions in 3 days. The report downloads
  the real prices again, decides everything a second time, and lists every difference.
- It compares the prices paid with the real market, and checks stops, double buys, leftovers and lost time.
