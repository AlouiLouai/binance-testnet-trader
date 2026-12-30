// Turns the bot's snapshot and live prices into what the screens show. No React here, so it is easy to test.
export const FEE = 0.001; // the testnet charges nothing; real Binance takes 0.10% of every buy and sale

const sum = (list, f) => list.reduce((total, x) => total + f(x), 0);
const mean = (list) => (list.length ? sum(list, (t) => t.net) / list.length : null);

function priced(t, prices) {
  const fees = (value) => FEE * (t.bought + t.sold + value);
  if (t.closed) return { ...t, value: 0, fees: fees(0), net: t.result - fees(0) };
  const now = prices[t.coin]?.price ?? t.price;
  const value = t.price ? t.value * (now / t.price) : t.value;
  return { ...t, price: now, value, fees: fees(value), net: t.sold + value - t.bought - fees(value) };
}

export function summarise(mode, prices = {}) {
  const trades = mode.trades.map((t) => priced(t, prices));
  const open = trades.filter((t) => !t.closed);
  const closed = trades.filter((t) => t.closed);
  const wins = closed.filter((t) => t.net > 0);
  const losses = closed.filter((t) => t.net <= 0);
  const order = [...closed].sort((a, b) => b.net - a.net);
  const net = sum(trades, (t) => t.net);
  const fees = sum(trades, (t) => t.fees);
  const share = net / mode.start;

  let peak = 0;
  let drop = 0;
  for (const [, value] of [...(mode.history ?? []), [0, share]]) {
    peak = Math.max(peak, value);
    drop = Math.max(drop, (peak - value) / (1 + peak));
  }

  const coins = {};
  for (const t of closed) {
    const c = (coins[t.coin] ??= { coin: t.coin, count: 0, wins: 0, net: 0 });
    c.count += 1;
    c.wins += t.net > 0 ? 1 : 0;
    c.net += t.net;
  }

  const events = trades
    .flatMap((t) => [
      { key: `${t.coin}${t.opened}buy`, coin: t.coin, at: t.opened, kind: "Bought", amount: t.bought },
      ...(t.closed
        ? [{ key: `${t.coin}${t.opened}sell`, coin: t.coin, at: t.closed, kind: t.why === "Stop" ? "Stop sold" : "Sold", net: t.net }]
        : []),
    ])
    .sort((a, b) => b.at - a.at);

  const next = (mode.watch ?? [])
    .filter((w) => !w.held)
    .map((w) => {
      const price = prices[w.coin]?.price ?? w.price;
      return { ...w, price, day: prices[w.coin]?.day, gap: w.buy_above / price - 1 };
    })
    .sort((a, b) => a.gap - b.gap);

  return {
    open, closed, wins, losses, events, next, net, fees, share, drop,
    gross: net + fees,
    invested: sum(open, (t) => t.value),
    better: mode.market == null ? null : share - mode.market,
    unprotected: open.filter((t) => !t.stop).map((t) => t.coin),
    averageWin: mean(wins),
    averageLoss: mean(losses),
    best: order[0],
    worst: order.at(-1),
    byCoin: Object.values(coins).sort((a, b) => b.net - a.net),
  };
}

// Closed trades per calendar day on the viewer's own clock, oldest first, ending today.
export function perDay(closed, now, count = 7) {
  const days = Array.from({ length: count }, (_, i) => {
    const date = new Date(now * 1000);
    date.setHours(12, 0, 0, 0);
    date.setDate(date.getDate() - (count - 1 - i));
    return { date, id: date.toDateString(), net: 0, count: 0 };
  });
  for (const t of closed) {
    const day = days.find((d) => d.id === new Date(t.closed * 1000).toDateString());
    if (day) {
      day.net += t.net;
      day.count += 1;
    }
  }
  return days;
}

export function condition(data, key, now) {
  const mode = data.modes[key];
  const age = Math.max(0, now - data.updated);
  const finished = mode.test && mode.test.done >= mode.test.hours;
  if (data.active !== key) return { state: "stopped", label: "Not running", age };
  if (!data.running) {
    return finished
      ? { state: "stopped", label: "Finished", age }
      : { state: "stopped", label: "Stopped", age, advice: "Open start-bot.cmd on the laptop to continue." };
  }
  if (age >= 300) {
    return { state: "silent", label: "No signal", age, advice: "Check that the laptop is on and online, then open start-bot.cmd." };
  }
  return { state: "running", label: "Running", age };
}
