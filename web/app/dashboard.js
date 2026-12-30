"use client";
import { useEffect, useState } from "react";

const usd = (n) => n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const signed = (n) => (Math.abs(n) < 0.005 ? "0.00" : (n > 0 ? "+" : "−") + usd(Math.abs(n)));
const price = (n) => n.toLocaleString("en-US", { maximumSignificantDigits: n >= 1000 ? 7 : 4 });
const pct2 = (n) => (n > 0.00005 ? "+" : n < -0.00005 ? "−" : "") + Math.abs(n * 100).toFixed(2) + "%";
const tone = (n) => (Math.abs(n) < 0.005 ? "" : n > 0 ? "up" : "down");

function ago(s) {
  if (s < 90) return "just now";
  if (s < 5400) return `${Math.round(s / 60)} min ago`;
  if (s < 129600) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} days ago`;
}

function Stat({ label, value, className = "", sub }) {
  return (
    <div className="stat">
      <dt>{label}</dt>
      <dd className={className}>
        {value}
        {sub && <small>{sub}</small>}
      </dd>
    </div>
  );
}

// One trade: two short lines on a phone, one row on a wide screen.
function Row({ coin, tag, details, right, rightClass }) {
  return (
    <li>
      <b>{coin}</b>
      {tag && <span className="tag">{tag}</span>}
      <span className="details">
        {details.filter(Boolean).map(([label, value, bad]) => (
          <span key={label}>
            {label} <em className={bad ? "down" : ""}>{value}</em>
          </span>
        ))}
      </span>
      <strong className={rightClass}>{right}</strong>
    </li>
  );
}

function List({ title, note, items, first, empty }) {
  const [all, setAll] = useState(false);
  if (!items.length && !empty) return null;
  return (
    <section>
      <h2>
        {title} {items.length > 0 && <span className="dim">{items.length}</span>}
        {note && <span className="note">{note}</span>}
      </h2>
      {items.length ? <ul>{all ? items : items.slice(0, first)}</ul> : <p className="empty">{empty}</p>}
      {items.length > first && (
        <button className="more" onClick={() => setAll(!all)}>
          {all ? "Show less" : `Show all ${items.length}`}
        </button>
      )}
    </section>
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
  const net = profit - (mode.fees ?? 0);
  const today = new Date(now * 1000).toDateString();
  const tradesToday = mode.trades.filter((t) => new Date(t.opened * 1000).toDateString() === today).length;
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
        <Stat label="Balance" value={usd(mode.balance)} sub={`${signed(profit)} profit`} />
        <Stat label="After real fees" value={signed(net)} className={tone(net)} sub={pct2(net / mode.start)} />
        <Stat
          label="Market"
          value={mode.market == null ? "–" : pct2(mode.market)}
          sub={mode.market == null ? "" : net / mode.start >= mode.market ? "bot is ahead" : "bot is behind"}
        />
        <Stat
          label="Won"
          value={closed.length ? `${Math.round((wins / closed.length) * 100)}%` : "–"}
          sub={`${wins} of ${closed.length}`}
        />
      </dl>

      <List
        title="Open"
        first={8}
        items={open.map((t) => (
          <Row
            key={t.coin + t.opened}
            coin={t.coin}
            details={[
              ["Bought", price(t.entry)],
              ["Now", price(t.price)],
              ["Stop", t.stop ? price(t.stop) : "none", !t.stop],
            ]}
            right={signed(t.result)}
            rightClass={tone(t.result)}
          />
        ))}
      />

      <List
        title="Closed"
        first={10}
        note={<span suppressHydrationWarning>{tradesToday} bought today</span>}
        empty="No closed trades yet."
        items={closed.map((t) => (
          <Row
            key={t.coin + t.opened}
            coin={t.coin}
            tag={t.why}
            details={[
              ["Bought", usd(t.bought)],
              ["Sold", usd(t.sold)],
              ["", <time key="t" suppressHydrationWarning>{when(t.closed)}</time>],
            ]}
            right={signed(t.result)}
            rightClass={tone(t.result)}
          />
        ))}
      />

      <List
        title="Next buys"
        first={5}
        items={watch.map((w) => (
          <Row
            key={w.coin}
            coin={w.coin}
            details={[
              ["Price", price(w.price)],
              ["Buys above", price(w.buy_above)],
            ]}
            right={pct2(w.gap)}
          />
        ))}
      />
    </main>
  );
}
