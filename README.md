# Binance testnet trader

Fake money only. The bot has no way to trade on a real account, and its strategy narrowly failed its own
loss limit (`engine/docs/BACKTEST_V2.md`), so do not use it with real money.

| Double-click | What it does |
|---|---|
| `start-dashboard.cmd` | Opens the trade dashboard at http://localhost:3000 |
| `start-24h-test.cmd` | 24-hour behaviour test with frequent trades, then a report in `engine/data` |
| `start-bot.cmd` | The real strategy; may go weeks without trading |
| `autostart-on.cmd` / `autostart-off.cmd` | Start the bot with Windows, or stop doing so |

Run only one of the two bot files at a time. The dashboard can stay open alongside either.

## If the laptop is off or offline
- Stop orders stay on Binance and still protect every holding.
- The bot reconnects by itself and checks its orders against Binance before doing anything new.
- A missed sale is made as soon as it is back.
- A missed buy is still made later that day if the price is at most 2% above the signal. After that it is skipped.
- The 24-hour test pauses and continues, so it ends after 24 working hours.

## Folders
- `engine/bot` the trader, `engine/tests` its tests, `engine/research` the backtests, `engine/docs` rules and results
- `engine/data` trade history, logs and reports. Do not delete `bot.sqlite`: it is the bot's memory.
- `engine/.env` your testnet keys. Never share or upload it.
- `web` the Next.js dashboard

## Commands (run inside `engine`)
| Command | What it does |
|---|---|
| `python -m bot.bot status` | Balance and trades as text |
| `python -m bot.bot check` | Tests the keys and shows this month's coins |
| `python -m bot.bot test24 --hours 1` | A shorter test |
| `python -m bot.bot reset-kill` | Allows buying again after the 30% loss limit |
| `python -m unittest discover tests` | Runs the tests |

An empty file named `KILL` inside `engine` blocks new buys. Exits still work.

## Online dashboard
https://testnet-trades.vercel.app shows the same data from anywhere. Anyone with the link can see it.

The bot runs on the laptop and sends its data to an Upstash Redis database (`UPSTASH_...` in `engine/.env`).
The website reads it with a separate key that can only read that one item. Binance keys are never on Vercel.

After changing `web`, deploy again from inside that folder: `npx vercel@latest deploy --prod`
