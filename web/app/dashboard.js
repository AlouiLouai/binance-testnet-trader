"use client";
import { useEffect, useState } from "react";

const usd = (n) => n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const signed = (n) => (Math.abs(n) < 0.005 ? "0.00" : (n > 0 ? "+" : "−") + usd(Math.abs(n)));
const price = (n) => n.toLocaleString("en-US", { maximumSignificantDigits: n >= 1000 ? 7 : 4 });
const pct = (n) => (n > 0 ? "+" : n < 0 ? "−" : "") + Math.abs(n * 100).toFixed(1) + "%";
const tone = (n) => (Math.abs(n) < 0.005 ? "" : n > 0 ? "up" : "down");

function ago(s) {
  if (s < 90) return "just now";
  if (s < 5400) return `${Math.round(s / 60)} min ago`;
  if (s < 129600) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} days ago`;
}

function Stat({ label, value, className = "", unit }) {
  return (
    <div className="stat">
      <dt>{label}</dt>
      <dd className={className}>
        {value}
        {unit && <small> {unit}</small>}
      </dd>
    </div>
  );
}

export default function Dashboard({ initial, now: serverNow }) {
  const [data, setData] = useState(initial);
  const [now, setNow] = useState(serverNow);
  const [picked, setPicked] = useState(null);

  useEffect(() => {
    const load = async () => {
      try {
        const res = await fetch("/api/snapshot", { cache: "no-store" });
        const next = res.ok && (await res.json());
        if (next) setData(next);
      } catch {} // keep showing the last data; the status line shows its age
      setNow(Date.now() / 1000);
    };
    const id = setInterval(load, 20000);
    return () => clearInterval(id);
  }, []);

  const modes = data?.modes ?? {};
  const keys = Object.keys(modes);
  if (!keys.length) {
    return (
      <main>
        <h1>Trades</h1>
        <p className="empty">No data yet. Start the bot and it will appear here within a minute or two.</p>
      </main>
    );
  }

  const busiest = keys.find((k) => modes[k].trades.length) ?? keys[0];
  const key = modes[picked] ? picked : data.running ? data.active : busiest;
  const mode = modes[key];
  const age = now - data.updated;
  const live = data.running && age < 300 && data.active === key;
  const open = mode.trades.filter((t) => !t.closed);
  const closed = mode.trades.filter((t) => t.closed);
  const wins = closed.filter((t) => t.result > 0).length;
  const profit = mode.balance - mode.start;
  const total = closed.reduce((sum, t) => sum + t.result, 0);
  const watch = mode.watch.filter((w) => !w.held);
  const when = (t) =>
    new Date(t * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

  return (
    <main>
      <header>
        <h1>Trades</h1>
        <p className="status">
          <i className={live ? "dot on" : "dot"} />
          {live ? "Running" : "Stopped"}
          <span>· {ago(age)}</span>
        </p>
        <span className="badge">Testnet</span>
      </header>

      {keys.length > 1 && (
        <nav aria-label="Account">
          {keys.map((k) => (
            <button key={k} aria-pressed={k === key} onClick={() => setPicked(k)}>
              {modes[k].name}
            </button>
          ))}
        </nav>
      )}

      {mode.killed && <p className="alert">Buying stopped: 30% loss limit reached</p>}

      <dl className="stats">
        <Stat label="Balance" value={usd(mode.balance)} unit="USDT" />
        <Stat label="Profit" value={signed(profit)} className={tone(profit)} />
        <Stat label="Won" value={closed.length ? `${wins} of ${closed.length}` : "–"} />
        <Stat label="Cash" value={usd(mode.cash)} />
      </dl>

      {open.length > 0 && (
        <section>
          <h2>Open</h2>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Coin</th>
                  <th>Bought at</th>
                  <th>Now</th>
                  <th>Stop</th>
                  <th>Result</th>
                </tr>
              </thead>
              <tbody>
                {open.map((t) => (
                  <tr key={t.coin + t.opened}>
                    <th scope="row">{t.coin}</th>
                    <td>{price(t.entry)}</td>
                    <td>{price(t.price)}</td>
                    <td>{t.stop ? price(t.stop) : <b className="down">none</b>}</td>
                    <td className={tone(t.result)}>{signed(t.result)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section>
        <h2>Closed</h2>
        {closed.length === 0 ? (
          <p className="empty">No closed trades yet.</p>
        ) : (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Coin</th>
                  <th>Bought</th>
                  <th>Sold</th>
                  <th>Result</th>
                  <th className="wide">Why</th>
                  <th className="wide">When</th>
                </tr>
              </thead>
              <tbody>
                {closed.map((t) => (
                  <tr key={t.coin + t.opened}>
                    <th scope="row">{t.coin}</th>
                    <td>{usd(t.bought)}</td>
                    <td>{usd(t.sold)}</td>
                    <td className={tone(t.result)}>{signed(t.result)}</td>
                    <td className="wide dim">{t.why}</td>
                    <td className="wide dim" suppressHydrationWarning>
                      {when(t.closed)}
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <th scope="row">Total</th>
                  <td />
                  <td />
                  <td className={tone(total)}>{signed(total)}</td>
                  <td className="wide" />
                  <td className="wide" />
                </tr>
              </tfoot>
            </table>
          </div>
        )}
      </section>

      {watch.length > 0 && (
        <section>
          <h2>Next buys</h2>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Coin</th>
                  <th>Price</th>
                  <th>Buys above</th>
                  <th>Needs</th>
                </tr>
              </thead>
              <tbody>
                {watch.map((w) => (
                  <tr key={w.coin}>
                    <th scope="row">{w.coin}</th>
                    <td>{price(w.price)}</td>
                    <td>{price(w.buy_above)}</td>
                    <td>{pct(w.gap)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </main>
  );
}
