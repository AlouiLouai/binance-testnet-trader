"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { condition, summarise } from "../lib/trades";
import useLivePrices from "./live";
import { ago, Choice, Icon, span } from "./parts";
import { Home, Next, Trades } from "./views";

const VIEWS = [["home", "Home"], ["trades", "Trades"], ["next", "Next buys"]];
const NAMES = { f: "3-day test", s: "Slow strategy" };

// The clock ticks every second; new data is asked for only when the bot should have sent some.
function useSnapshot(initial, serverNow) {
  const [data, setData] = useState(initial);
  const [now, setNow] = useState(serverNow);
  const [online, setOnline] = useState(true);
  const latest = useRef(initial);

  useEffect(() => {
    let asked = 0;
    const load = async () => {
      asked = Date.now() / 1000;
      try {
        const res = await fetch("/api/snapshot", { cache: "no-store" });
        const next = res.ok && (await res.json());
        setOnline(Boolean(next));
        if (next) {
          latest.current = next;
          setData(next);
        }
      } catch {
        setOnline(false); // keep showing the last data
      }
    };
    const tick = () => {
      if (document.hidden) return;
      const t = Date.now() / 1000;
      const age = t - (latest.current?.updated ?? 0);
      setNow(t);
      if (age > 62 && t - asked > (age < 300 ? 8 : 30)) load();
    };
    tick();
    const id = setInterval(tick, 1000);
    document.addEventListener("visibilitychange", tick);
    return () => {
      clearInterval(id);
      document.removeEventListener("visibilitychange", tick);
    };
  }, []);

  return { data, now, online };
}

function useView() {
  const [view, setView] = useState("home");
  useEffect(() => {
    const read = () => setView(VIEWS.find(([k]) => k === location.hash.slice(1))?.[0] ?? "home");
    read();
    addEventListener("hashchange", read);
    return () => removeEventListener("hashchange", read);
  }, []);
  const go = (to) => {
    location.hash = to;
    scrollTo(0, 0);
  };
  return [view, go];
}

export default function Dashboard({ initial, now: serverNow }) {
  const { data, now, online } = useSnapshot(initial, serverNow);
  const [view, go] = useView();
  const [picked, setPicked] = useState(null);

  // An account that has never traded and is not in use is only noise.
  const modes = data?.modes ?? {};
  const keys = Object.keys(modes).filter((k, _, all) => all.length === 1 || k === data.active || modes[k].trades.length);
  const key = keys.includes(picked) ? picked : keys.includes(data?.active) ? data.active : keys[0];
  const mode = modes[key];
  const coins = useMemo(
    () => new Set([...(mode?.trades ?? []).filter((t) => !t.closed), ...(mode?.watch ?? [])].map((t) => t.coin)),
    [mode],
  );
  const prices = useLivePrices(coins);
  const s = useMemo(() => mode && summarise(mode, prices), [mode, prices]);

  if (!mode) {
    return (
      <main>
        <h1>Trades</h1>
        <p className="empty">{online ? "No data yet. Start the bot and it will appear here within a minute or two." : "Cannot load the data. Check your internet connection."}</p>
      </main>
    );
  }

  const status = condition(data, key, now);
  const live = Object.keys(prices).length > 0;
  const problem = !online ? "Cannot refresh. Showing the last data."
    : status.state === "silent" ? `No news from the bot for ${span(status.age)}. ${status.advice}`
      : data.active === key && data.problem ? [data.problem, status.advice].filter(Boolean).join(". ")
        : status.advice ? `The bot is stopped. ${status.advice}`
          : mode.killed ? "Buying stopped: the 30% loss limit was reached" : null;

  return (
    <>
      <header>
        <div>
          <h1>{NAMES[key] ?? mode.name}</h1>
          <p className={`status ${status.state}`}>
            <i /> {status.label} <span>{live ? "Live prices" : `Updated ${ago(status.age)}`}</span>
          </p>
        </div>
        <nav aria-label="Pages">
          {VIEWS.map(([k, label]) => (
            <button key={k} aria-current={view === k ? "page" : undefined} onClick={() => go(k)}>
              <Icon name={k} />{label}
            </button>
          ))}
        </nav>
      </header>
      <main>
        {keys.length > 1 && <Choice label="Account" value={key} onChange={setPicked} options={keys.map((k) => [k, NAMES[k] ?? modes[k].name])} />}
        {problem && <p className="alert" role="status">{problem}</p>}
        {view === "home" && <Home key={key} mode={mode} s={s} now={now} status={status} problem={problem} go={go} />}
        {view === "trades" && <Trades key={key} s={s} now={now} />}
        {view === "next" && <Next s={s} candle={key !== "f" ? "daily" : data.bar === 14400 ? "4-hour" : "5-minute"} paused={key === data.active && data.calm === false} />}
        <footer>Binance testnet, fake money</footer>
      </main>
    </>
  );
}
