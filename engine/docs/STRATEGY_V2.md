# v2: multi-coin trend basket (frozen 2026-12-30, before its backtest was run)

Second design tried. v1's result was known and prompted the smaller sizes and the trim rule, so this
history is no longer out of sample. **A pass only earns paper trading. If v2 fails, there is no v3 on
this history.**

## Rules
- **Coins:** on the 1st of each month, the 10 USDT spot pairs with the highest median daily volume over
  the previous 90 days, using data to the previous month's last close, with 120+ days of history.
  Delisted coins are included in the test. Stablecoins, fiat, gold, wrapped coins, leveraged tokens and
  tokenised stocks are excluded by type (`bot/universe.py`). A ticker returning after a gap of more
  than 3 days counts as a new coin. A held coin that leaves the list keeps its normal exit.
- **Buy / sell:** as v1. Close above the previous 55-day high; close below the previous 20-day low.
- **Size at entry:** min(20%, 5% / annualised 30-day volatility) of equity. Entries share cash pro rata.
  Orders under 10 USDT are skipped. No leverage.
- **Trim:** if a position closes above 1.5x its current target weight, sell down to target at next open.
  Never top up.
- **Stop:** resting, 20% below the entry fill, resized after each trim.
- **Kill switch:** 30% drawdown, live only.

## Costs
Fee 0.10%. Slippage 0.05% for BTC/ETH, 0.15% for others, plus 1.0% on stop fills. A delisted holding is
sold at its last close less 10%. Idle cash earns nothing.

## Gates (all required, one run)
1. Beats 3% a year.
2. Sharpe at least that of BTC buy-and-hold, 50/50 BTC/ETH, and an equal-weight monthly-rebalanced
   hold of the same top 10.
3. Max drawdown under 30%, and at most 60% of the 50/50's.
4. Profitable at doubled costs.
5. Profitable without its best 3 trades (daily contributions removed, then recompounded).
6. Profitable when rerun without its single best coin.
7. From 2022-01-01 with fresh capital: beats 3% a year.
8. At least 7 of 9 neighbours (40/55/70 x 15/20/25) profitable.

Before the run, the engine must reproduce v1's published numbers and pass synthetic stop, trim and
delisting tests. A rerun is allowed only for a proven code bug, with both results disclosed.

## Live difference from the backtest (found on testnet, 2026-12-30)
Binance refuses sell stops more than 20% below the 5-minute average price. The live stop is placed at the
lowest accepted level (about 19.6% below) and moved down towards 20% below entry as the price falls. A very
fast crash, or a fall while the bot is off, can therefore trigger it earlier than in the backtest.

## Late buys (added 2026-12-30, not in the backtest)
The bot runs on a laptop that is not always on. The agreed one-hour limit on entries is relaxed: later the
same UTC day it still buys if the price is above the breakout level and at most 2% above the signal close.
The backtest always buys at the daily open, so these entries can be worse than it assumed.
