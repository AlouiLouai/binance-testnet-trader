# Binance testnet trader

Fake money only. The bot has no way to trade on a real account, and its strategy narrowly failed its own
loss limit (`engine/docs/BACKTEST_V2.md`), so do not use it with real money.

| Double-click | What it does |
|---|---|
| `start-dashboard.cmd` | Opens the trade dashboard at http://localhost:3000 |
| `start-24h-test.cmd` | 24-hour behaviour test with frequent trades, then a report in `engine/data` |
| `start-bot.cmd` | The real strategy; may go weeks without trading |

Run only one of the two bot files at a time. The dashboard can stay open alongside either.
Keep the laptop on, plugged in and with the lid open. Closing the bot leaves its stop orders on Binance.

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

## Put the dashboard online (free)
The bot keeps running on the laptop and sends its data to a small free database that the website reads.
1. Create a free Redis database at https://upstash.com and copy its REST URL and token.
2. Add both to `engine/.env` as `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN`, then restart the bot.
3. In a terminal inside `web`, run `npx vercel` and follow the questions.
4. In the Vercel project settings, add the same two variables, then run `npx vercel --prod`.

Anyone with the link can see the trades. Never put the Binance keys on Vercel; the website does not need them.
