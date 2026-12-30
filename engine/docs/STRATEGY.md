# Agreed v1 strategy (frozen 2026-12-30, before any backtest was run)

Agreed between the `binance-trader` and `crypto-engineer` agents after two rounds.

## Rules
- Spot, long or flat, BTCUSDT and ETHUSDT. No leverage, no shorting.
- Signals use closed daily (UTC) mainnet candles. Execution is just after the next open.
- Buy when the close is above the highest high of the previous 55 days.
- Sell when the close is below the lowest low of the previous 20 days.
- Resting market stop 20% below the entry fill.
- Size per coin: 50% x min(1, 40% / annualised 30-day volatility) of equity, set at entry.
- At 30% drawdown from peak, new entries stop until a manual reset. Exits stay active.
- One stop can cost about 10% of equity; both together about 20%, plus gaps.

## Backtest gates (all required, no tuning after a failure)
Costs: 0.10% fee + 0.05% slippage per side. Kill switch off. Drawdown on daily closes.
1. Beats cash at 3% a year.
2. Sharpe at least that of 50/50 BTC/ETH buy-and-hold.
3. Max drawdown at most 60% of buy-and-hold's.
4. Max drawdown under 30%.
5. Profitable at doubled costs.
6. Each coin profitable alone.
7. Profitable without the best trade.
8. At least 7 of 9 neighbours (entry 40/55/70 x exit 15/20/25) profitable.

A pass means "not rejected", not "proven". A fail means no recommendation for real money.

## After the backtest
- Testnet, 14 days: judges the software only. Testnet prices are not real, so its profit means nothing.
- Paper trading on real prices, 3+ months: the first genuine out-of-sample evidence.
- Real money: the user's decision only. This code has no mainnet order path.

## Considered and rejected for v1
Market making, triangular arbitrage, scalping, listing sniping (too slow or too costly for a
retail account); grid and martingale DCA (hidden crash risk); funding carry (deferred: needs futures).
