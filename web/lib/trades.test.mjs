import test from "node:test";
import assert from "node:assert/strict";
import { summarise, perDay, condition } from "./trades.js";

const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} is not ${b}`);
const mode = {
  start: 1000, market: -0.01, history: [[1, 0.02, 0], [2, -0.031, 0]],
  trades: [
    { coin: "BTC", bought: 100, sold: 0, value: 110, price: 11, entry: 10, stop: 9, opened: 50, closed: null, result: 10 },
    { coin: "ETH", bought: 100, sold: 105, opened: 10, closed: 40, why: "Signal", result: 5 },
    { coin: "ETH", bought: 100, sold: 100.1, opened: 5, closed: 9, why: "Stop", result: 0.1 },
  ],
  watch: [{ coin: "SOL", price: 10, buy_above: 12 }, { coin: "XRP", price: 10, buy_above: 11 }, { coin: "BTC", held: true }],
};

test("profit, fees and balance add up, and open trades follow the live price", () => {
  const s = summarise(mode);
  near(s.fees, 0.21 + 0.205 + 0.2001);
  near(s.gross, 15.1);
  near(s.net, s.gross - s.fees);
  near(summarise(mode, { BTC: { price: 12 } }).gross, 25.1);
  near(s.better, s.share + 0.01);
});

test("a gain smaller than its fees counts as a loss", () => {
  const s = summarise(mode);
  assert.deepEqual([s.wins.length, s.losses.length, s.worst.closed], [1, 1, 9]);
  assert.deepEqual(s.byCoin.map((c) => [c.coin, c.count, c.wins]), [["ETH", 2, 1]]);
});

test("biggest drop is measured from the highest point", () => near(summarise(mode).drop, 0.051 / 1.02));

test("events are newest first and next buys are closest first", () => {
  const s = summarise(mode, { SOL: { price: 11.9 } });
  assert.deepEqual(s.events.map((e) => e.kind + e.coin), ["BoughtBTC", "SoldETH", "BoughtETH", "Stop soldETH", "BoughtETH"]);
  assert.deepEqual(s.next.map((n) => n.coin), ["SOL", "XRP"]);
});

test("days end today and ignore older trades", () => {
  const now = new Date(2027, 0, 2, 0, 30).getTime() / 1000;
  const days = perDay([{ closed: now - 60, net: 2 }, { closed: now - 3600, net: -1 }, { closed: now - 30 * 86400, net: 9 }], now, 3);
  assert.deepEqual(days.map((d) => [d.date.getDate(), d.net, d.count]), [[31, 0, 0], [1, -1, 1], [2, 2, 1]]);
});

test("condition tells running, silent, stopped and finished apart", () => {
  const at = (extra, now = 100, done = 1) =>
    condition({ updated: 90, running: true, active: "f", modes: { f: { test: { hours: 2, done } } }, ...extra }, "f", now).label;
  assert.deepEqual([at({}), at({}, 1000), at({ running: false }), at({ running: false }, 100, 2), at({ active: "s" })],
    ["Running", "No signal", "Stopped", "Finished", "Not running"]);
});
