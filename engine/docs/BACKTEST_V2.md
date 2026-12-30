# v2 multi-coin backtest: FAILED (8 of 9 checks), run once on 2026-12-30, not tuned

Period 2018-01-01 to 2026-12-29. 209 trades in 35 coins, chosen month by month without hindsight.

| | Bot v2 | 50/50 BTC+ETH | BTC only | Top-10 basket |
|---|---|---|---|---|
| Growth of 10,000 USDT | 33,500 | 28,000 | 35,000 | 8,600 |
| Return per year | 14.4% | 12.1% | 14.9% | -1.7% |
| Sharpe | 0.78 | 0.52 | 0.54 | 0.40 |
| Worst drawdown | **30.3%** | 88.1% | 81.2% | 88.8% |

- **Failed check:** drawdown 30.3% against a limit of 30%. It bottomed on 2023-08-17.
- Passed: all other checks, including doubled costs, without the best 3 trades, without the best coin,
  from 2022 only (8.4% a year), and 9 of 9 neighbouring settings.
- 42% of trades won. Losing years: 2018 -7%, 2022 -11%, 2026 -9%.
- The 55/15 and 70/15 neighbours stayed under 30%. Switching to them now would be tuning on the answer.
- Smaller sizes and the trim rule were chosen after seeing v1 fail, so this is not out-of-sample evidence.

Agreed consequence: no recommendation for real money, and no v3 on this history. Testnet use is a
software test. Forward results on new data are the only honest evidence from here.

The first launch was stopped, with no results printed, to fix a slow benchmark loop. The rules did not change.
Reproduce with `python -m research.backtest_v2`.

The live 30% kill switch is not in these numbers. The 30.3% drawdown in August 2023 would have tripped it, so
the live bot would have stopped buying there until a manual reset, and the later growth assumes that reset.
