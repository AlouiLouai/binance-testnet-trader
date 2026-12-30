# Backtest result: FAILED (7 of 8 gates), run once on 2026-12-30, not tuned

Period 2017-10-27 to 2026-12-29, BTCUSDT + ETHUSDT, 0.10% fee + 0.05% slippage per side.

| | Strategy | 50/50 buy-and-hold |
|---|---|---|
| Growth of 10,000 USDT | about 144,000 | about 67,000 |
| Return per year | 33.7% | 23.0% |
| Sharpe | 1.02 | 0.65 |
| Worst drawdown | **45.2%** | 88.3% |

45 trades, 49% winners, 3 stop-outs, about 31% invested on average.

- **Failed gate:** drawdown 45.2% against a limit of 30%.
- The drop ran from May 2021 to August 2023.
- The live 30% kill switch is not in these numbers. Drawdown first passed 30% on 2018-02-05, so the
  live bot would have stopped buying there until a manual reset.
- 2026 so far: -10.1%. 2025: +6.8%.
- One trade made 30% of all profit, and most growth came from 2019-2021.
- BTC and ETH were chosen knowing they survived, and 45 trades is a small sample.

Under the agreed rules this means **no recommendation for real money**.
Details: run `python -m research.backtest` (writes `data/backtest.json` and the trade list).
