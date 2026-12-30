# Funding carry backtest: FAILED (5 of 7 checks), run once on 2026-12-30, not tuned

Period 2019-09-18 to 2026-12-29, 233 positions, about 4 held at a time.

| | Result | Limit |
|---|---|---|
| Return per year, whole period | 5.6% | over 5% |
| Worst drop | 8.9% | under 10% |
| From 2022, per year | **2.5%** | over 3% |
| Last 24 months, per year | **1.1%** | over 3% |

By year: 2020 +10.9%, 2021 +18.5%, 2022 +2.5%, 2023 +3.1%, 2024 +4.5%, 2025 +3.1%, 2026 -0.8%.

The income was real in 2020-2021 and has mostly faded. It now earns less than the 3% cash rate used
as a benchmark, while adding futures and liquidation risk (20 simulated liquidations). Not added to the bot.
Reproduce with `python -m research.funding`, then `python -m research.carry`.
