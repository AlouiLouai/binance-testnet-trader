# Funding carry (frozen 2026-12-30, before any data was tested)

A different income source from v1/v2: futures traders who are long usually pay a "funding" fee to those
who are short. Holding a coin and shorting the same amount of its future collects that fee with little
exposure to price. It is a new hypothesis, not a retuned v2. Third design tried in total.

## Rules
- Coins: the same point-in-time monthly top 10 as v2, if a USDT perpetual exists for the coin.
- Enter at the daily open when average funding over the previous 7 days is above 10% a year.
- Exit when it falls below 5% a year, or when either market ends.
- Each coin gets 10% of equity: two thirds buys the coin, one third is margin for an equal short (2x).
- If the future rises 25% from the last setting, both legs are closed and reopened at full cost.
- If it rises 45% within that time before the daily reset, count a liquidation costing 5% of the position.

## Costs per side
Spot 0.10% fee, futures 0.05% fee, plus slippage on each leg of 0.05% for BTC/ETH and 0.15% for others.

## Checks (all required, one run)
1. More than 5% a year. 2. Worst drop under 10%. 3. Profitable at doubled costs.
4. From 2022 with fresh capital: more than 3% a year. 5. Last 24 months: more than 3% a year.
6. Profitable without its best coin. 7. At least 7 of 9 neighbours (enter 5/10/15%, exit 0/5/8%, exit
below entry; invalid pairs count as failures) profitable.

Known weakness: coins whose futures data is no longer served are left out, which flatters the result.
