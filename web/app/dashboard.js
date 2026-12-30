"use client";
import { useEffect, useState } from "react";
import Chart from "./chart";
import useLivePrices from "./live";

const FEE = 0.001;
const usd = (n) => n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const signed = (n) => (Math.abs(n) < 0.005 ? "0.00" : (n > 0 ? "+" : "−") + usd(Math.abs(n)));
const price = (n) => n.toLocaleString("en-US", { maximumSignificantDigits: n >= 1000 ? 7 : 4 });
const pct = (n) => (n > 0.00005 ? "+" : n < -0.00005 ? "−" : "") + Math.abs(n * 100).toFixed(2) + "%";
const tone = (n) => (Math.abs(n) < 0.005 ? "" : n > 0 ? "up" : "down");
const clamp = (n) => Math.max(0, Math.min(1, n));
const WHY = {
  Signal: "Price fell to its exit level", Stop: "Stop order sold it", "Test end": "Sold because the test ended",
  "No stop": "Sold because no stop could be placed", Trim: "Position was too big",
};

function ago(s) {
  if (s < 90) return "just now";
  if (s < 5400) return `${Math.round(s / 60)} min ago`;
  if (s < 129600) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} days ago`;
}
function length(s) {
  if (s < 5400) return `${Math.max(1, Math.round(s / 60))} min`;
  if (s < 172800) return `${Math.round(s / 3600)} h`;
  return `${Math.round(s / 86400)} days`;
}
const when = (t) =>
  new Date(t * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

// A trade, with real fees taken off. Open ones follow the live price.
function withFees(t, prices) {
  if (t.closed) return { ...t, net: t.result - FEE * (t.bought + t.sold) };
  const now = prices[t.coin] ?? t.price;
  const value = t.price ? t.value * (now / t.price) : t.value;
  return { ...t, price: now, value, net: t.sold + value - t.bought - FEE * (t.bought + t.sold + value) };
}

function Item({ coin, right, rightClass, sub, facts, children }) {
  return (
    <li>
      <details>
        <summary>
          <b>{coin}</b>
          <strong className={rightClass}>{right}</strong>
          <span className="sub">{sub}</span>
          {children}
        </summary>
        <dl className="facts">
          {facts.map(([k, v]) => (
            <div key={k}><dt>{k}</dt><dd suppressHydrationWarning>{v}</dd></div>
          ))}
        </dl>
      </details>
    </li>
  );
}

function OpenTrade({ t, now }) {
  const left = t.stop ? t.price / t.stop - 1 : null;
  // The bar runs from the stop to the same distance above the buy price; the notch is the buy price.
  const span = t.stop ? 2 * (t.entry - t.stop) : 0;
  return (
    <Item
      coin={t.coin} right={signed(t.net)} rightClass={tone(t.net)}
      sub={t.stop ? `${Math.abs(left * 100).toFixed(1)}% ${left >= 0 ? "above" : "below"} its stop` : <em className="down">No stop order</em>}
      facts={[
        ["Paid", `${usd(t.bought)} USDT`], ["Worth now", `${usd(t.value)} USDT`],
        ["Buy price", price(t.entry)], ["Price now", price(t.price)],
        ["Stop", t.stop ? price(t.stop) : "None"], ["Held for", length(now - t.opened)],
      ]}
    >
      {span > 0 && (
        <span className="risk" aria-hidden="true">
          <i className={t.price >= t.entry ? "gain" : "loss"} style={{ width: `${clamp((t.price - t.stop) / span) * 100}%` }} />
        </span>
      )}
    </Item>
  );
}

function ClosedTrade({ t }) {
  return (
    <Item
      coin={t.coin} right={signed(t.net)} rightClass={tone(t.net)}
      sub={<span suppressHydrationWarning>{t.why === "Stop" ? "Stopped" : "Sold"} {when(t.closed)}</span>}
      facts={[
        ["Paid", `${usd(t.bought)} USDT`], ["Received", `${usd(t.sold)} USDT`],
        ["Fees on real Binance", `${usd(FEE * (t.bought + t.sold))} USDT`], ["Held for", length(t.closed - t.opened)],
        ["Why it sold", WHY[t.why] ?? t.why],
      ]}
    />
  );
}

function List({ items, empty }) {
  const [shown, setShown] = useState(12);
  if (!items.length) return <p className="empty">{empty}</p>;
  return (
    <>
      <ul>{items.slice(0, shown)}</ul>
      {items.length > shown && (
        <button className="more" onClick={() => setShown(shown + 30)}>Show more ({items.length - shown} left)</button>
      )}
    </>
  );
}

export default function Dashboard({ initial, now: serverNow }) {
  const [data, setData] = useState(initial);
  const [now, setNow] = useState(serverNow);
  const [online, setOnline] = useState(true);
  const [picked, setPicked] = useState(null);
  const [tab, setTab] = useState("open");
  const [only, setOnly] = useState("all");

  useEffect(() => {
    const load = async () => {
      if (document.hidden) return;
      setNow(Date.now() / 1000);
      try {
        const res = await fetch("/api/snapshot", { cache: "no-store" });
        const next = res.ok && (await res.json());
        if (next) setData(next);
        setOnline(Boolean(next));
      } catch {
        setOnline(false); // keep showing the last data
      }
    };
    const id = setInterval(load, 20000);
    document.addEventListener("visibilitychange", load); // fresh as soon as the app is opened again
    return () => {
      clearInterval(id);
      document.removeEventListener("visibilitychange", load);
    };
  }, []);

  const modes = data?.modes ?? {};
  const keys = Object.keys(modes);
  const busiest = keys.find((k) => modes[k].trades.length) ?? keys[0];
  const key = modes[picked] ? picked : data?.running ? data.active : busiest;
  const mode = modes[key];
  const prices = useLivePrices(
    new Set([...(mode?.trades ?? []).filter((t) => !t.closed), ...(mode?.watch ?? [])].map((t) => t.coin)),
  );

  if (!mode) {
    return (
      <main>
        <h1>Trades</h1>
        <p className="empty">{online ? "No data yet. Start the bot and it will appear here within a minute or two." : "Cannot load the data. Check your internet connection."}</p>
      </main>
    );
  }

  const age = Math.max(0, now - data.updated);
  const running = data.running && age < 300;
  const live = running && data.active === key;
  const trades = mode.trades.map((t) => withFees(t, prices));
  const open = trades.filter((t) => !t.closed);
  const closed = trades.filter((t) => t.closed);
  const wins = closed.filter((t) => t.net > 0);
  const net = trades.reduce((sum, t) => sum + t.net, 0);
  const share = net / mode.start;
  const today = new Date(now * 1000).toDateString();
  const boughtToday = trades.filter((t) => new Date(t.opened * 1000).toDateString() === today).length;
  const next = mode.watch
    .filter((w) => !w.held)
    .map((w) => ({ ...w, price: prices[w.coin] ?? w.price }))
    .map((w) => ({ ...w, gap: w.buy_above / w.price - 1 }))
    .sort((a, b) => a.gap - b.gap);
  const ahead = mode.market == null ? null : share - mode.market;
  const history = mode.history ?? [];
  const streaming = Object.keys(prices).length > 0;

  const alert = !online
    ? "Cannot refresh. Showing the last data."
    : data.problem && (age < 300 || !data.running)
      ? data.problem
      : data.running && !running
        ? `No news from the bot for ${length(age)}. Check that the laptop is on and online.`
        : mode.killed
          ? "Buying stopped: the 30% loss limit was reached"
          : null;

  const filtered = only === "all" ? closed : closed.filter((t) => t.net > 0 === (only === "won"));
  const tabs = [["open", "Open", open.length], ["closed", "Closed", closed.length], ["next", "Next buys", next.length]];
  const move = (e) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!step) return;
    const to = tabs[(tabs.findIndex(([k]) => k === tab) + step + tabs.length) % tabs.length][0];
    setTab(to);
    document.getElementById(`tab-${to}`)?.focus();
  };

  return (
    <main>
      <header>
        <p className="status">
          <i className={live ? "dot on" : "dot"} />
          {live ? "Running" : "Stopped"}
          <span>{ago(age)}</span>
        </p>
        {keys.length > 1 && (
          <nav aria-label="Account">
            {keys.map((k) => (
              <button key={k} aria-pressed={k === key} onClick={() => setPicked(k)}>{modes[k].name}</button>
            ))}
          </nav>
        )}
      </header>

      {alert && <p className="alert" role="status">{alert}</p>}

      <section className="hero">
        <h1>Result after fees</h1>
        <p className={`big ${tone(net)}`}>{signed(net)} <small>USDT</small></p>
        <p className="compare">
          {pct(share)}
          {ahead != null && (Math.abs(ahead) < 0.0005 ? ", level with the market" : `, ${Math.abs(ahead * 100).toFixed(2)}% ${ahead > 0 ? "ahead of" : "behind"} the market`)}
        </p>
        {history.length > 1 ? <Chart key={key} points={history} pct={pct} /> : live && <p className="empty">The chart starts after a few checks.</p>}
        <dl className="stats">
          <div><dt>Balance</dt><dd>{usd(mode.start + trades.reduce((s, t) => s + t.sold + (t.value ?? 0) - t.bought, 0))}</dd></div>
          <div><dt>Won</dt><dd>{closed.length ? `${wins.length} of ${closed.length}` : "None closed"}</dd></div>
          <div><dt>Bought today</dt><dd suppressHydrationWarning>{boughtToday}</dd></div>
        </dl>
        {mode.test && (
          <div className="progress">
            <span>Test {length(mode.test.done * 3600)} of {length(mode.test.hours * 3600)}</span>
            <progress max={mode.test.hours} value={mode.test.done} aria-label="Test progress" />
          </div>
        )}
      </section>

      <div className="tabs" role="tablist" aria-label="Trades" onKeyDown={move}>
        {tabs.map(([k, label, n]) => (
          <button
            key={k} id={`tab-${k}`} role="tab" aria-selected={tab === k} aria-controls="panel"
            tabIndex={tab === k ? 0 : -1} onClick={() => setTab(k)}
          >
            {label} <span>{n}</span>
          </button>
        ))}
      </div>

      <section id="panel" role="tabpanel" aria-labelledby={`tab-${tab}`}>
        {tab === "open" && (
          <List key="open" empty={next.length ? "Holding nothing right now. See Next buys for the closest coins." : "Holding nothing right now."}
            items={open.map((t) => <OpenTrade key={t.coin + t.opened} t={t} now={now} />)} />
        )}
        {tab === "closed" && (
          <>
            {closed.length > 0 && (
              <div className="filter" role="group" aria-label="Show">
                {[["all", "All", closed.length], ["won", "Won", wins.length], ["lost", "Lost", closed.length - wins.length]].map(([k, label, n]) => (
                  <button key={k} aria-pressed={only === k} onClick={() => setOnly(k)}>{label} {n}</button>
                ))}
              </div>
            )}
            <List key={only} empty={closed.length ? "None yet." : "No closed trades yet."}
              items={filtered.map((t) => <ClosedTrade key={t.coin + t.opened} t={t} />)} />
          </>
        )}
        {tab === "next" && (
          <List key="next" empty="The coins being watched appear here while the bot runs."
            items={next.map((w) => (
              <li key={w.coin} className="plain">
                <b>{w.coin}</b>
                <strong>{w.gap > 0 ? `${(w.gap * 100).toFixed(2)}% to go` : "At buy level"}</strong>
                <span className="sub">Now {price(w.price)}, buys above {price(w.buy_above)}</span>
              </li>
            ))} />
        )}
      </section>

      <footer>Binance testnet, fake money. {streaming ? "Prices are live." : "Prices are from the bot's last check."}</footer>
    </main>
  );
}
