"use client";
import { useRef, useState } from "react";
import { FEE, perDay } from "../lib/trades";
import { Days, Performance, Spark } from "./chart";
import { ago, Choice, Facts, Icon, List, Live, pct, price, signed, span, stamp, tone, usd, useInBrowser, When } from "./parts";

const WHY = {
  Signal: "Price fell to its exit level", Stop: "Price fell to the stop", "Test end": "The test ended",
  "No stop": "No stop could be placed", Trim: "Position was too big",
};

/* ---------- Home ---------- */

function Result({ mode, s, now, running }) {
  const live = [now, s.share, mode.market ?? 0];
  const total = mode.cash + s.invested;
  return (
    <section className="card hero">
      <h2>Result after fees</h2>
      <p className={`big ${tone(s.net)}`}><Live value={Math.round(s.net * 100)}>{signed(s.net)}</Live> <small>USDT</small></p>
      <p className="compare">
        {pct(s.share)} since the start
        {s.better != null && (
          <span>{Math.abs(s.better) < 0.0005 ? "About the same as just holding the coins"
            : `${Math.abs(s.better * 100).toFixed(2)}% ${s.better > 0 ? "better" : "worse"} than just holding the coins`}</span>
        )}
      </p>
      {mode.history?.length > 1
        ? <Performance all={mode.history} recent={mode.recent ?? []} live={running ? live : mode.history.at(-1)} />
        : running && <p className="empty">The chart starts after a few checks.</p>}
      <Facts items={[
        ["Before fees", signed(s.gross)],
        ["Fees on real Binance", signed(-s.fees)],
        ["Balance", usd(total)],
      ]} />
      <div className="split">
        <span className="track" aria-hidden="true"><i style={{ width: `${(s.invested / total) * 100}%` }} /></span>
        <p><span><b>{usd(s.invested)}</b> in coins</span><span><b>{usd(mode.cash)}</b> in cash</span></p>
      </div>
    </section>
  );
}

function Health({ mode, s, status, problem }) {
  const inBrowser = useInBrowser();
  const { test } = mode;
  const checks = test && test.ok != null ? test.ok + test.failed : 0;
  const running = status.state === "running";
  const rows = [
    [running, running ? `Checked the market ${span(status.age)} ago` : `Last check ${ago(status.age)}`],
    [!s.unprotected.length, !s.open.length ? "Holds nothing, so no stops are needed"
      : s.unprotected.length ? `No stop: ${s.unprotected.join(", ")}` : `${s.open.length === 1 ? "The coin it holds has" : `All ${s.open.length} coins have`} a stop`],
    checks > 0 && [test.ok / checks >= 0.95, `${test.ok} of ${checks} checks worked`],
    test?.offline != null && [test.offline < 300, test.offline + test.off < 60 ? "No time lost to internet or laptop"
      : `Lost ${span(test.offline)} without internet, ${span(test.off)} asleep or closed`],
  ].filter(Boolean);
  const good = !problem && rows.every(([ok]) => ok);
  const left = test ? Math.max(0, test.hours - test.done) * 3600 : 0;
  return (
    <section className="card health">
      <h2>Is the bot OK? <b className={good ? "up" : "down"}>{good ? "Yes" : "Look here"}</b></h2>
      <ul>
        {rows.map(([ok, text], i) => (
          <li key={i} className={ok ? "" : "bad"}><Icon name={ok ? "ok" : "bad"} /><span className="hidden">{ok ? "Good: " : "Problem: "}</span>{text}</li>
        ))}
      </ul>
      {test && (
        <div className="test">
          <progress max={test.hours} value={test.done} aria-label="Test progress" />
          <p>
            <span>{span(test.done * 3600)} of {span(test.hours * 3600)}</span>
            {left > 0 && running && inBrowser && <span>Ends about {stamp(Date.now() / 1000 + left)}</span>}
          </p>
        </div>
      )}
    </section>
  );
}

// From the stop on the left to the same distance above the price paid: the dot is the price now.
function Position({ t }) {
  const range = t.stop && t.entry > t.stop ? 2 * (t.entry - t.stop) : 0;
  if (!range) return null;
  const at = Math.max(0, Math.min(1, (t.price - t.stop) / range)) * 100;
  return (
    <span className="position">
      <span className="track" aria-hidden="true">
        <i className={t.price >= t.entry ? "gain" : "loss"} style={{ left: `${Math.min(50, at)}%`, width: `${Math.abs(at - 50)}%` }} />
        <u />
        <s className={t.price >= t.entry ? "gain" : "loss"} style={{ left: `${at}%` }} />
      </span>
      <span className="ends"><span>Stop {price(t.stop)}</span><span>Paid {price(t.entry)}</span></span>
    </span>
  );
}

function Holding({ t, now }) {
  return (
    <li>
      <details>
        <summary>
          <b>{t.coin}</b>
          <strong className={tone(t.net)}><Live value={Math.round(t.net * 100)}>{signed(t.net)}</Live></strong>
          <span className="sub">Now <Live value={t.price}>{price(t.price)}</Live></span>
          <span className="sub end">{pct(t.net / t.bought)}</span>
          {t.stop ? <Position t={t} /> : <em className="down">No stop order</em>}
        </summary>
        <div className="inside">
          {t.spark?.length > 1 && <Spark values={[...t.spark, t.price]} entry={t.entry} stop={t.stop} />}
          <Facts items={[
            ["Paid", `${usd(t.bought)} USDT`], ["Worth now", `${usd(t.value)} USDT`],
            ["Bought", <When key="w" t={t.opened} />], ["Held for", span(now - t.opened)],
            t.stop && ["Above its stop", pct(t.price / t.stop - 1)], ["Fees on real Binance", `${usd(t.fees)} USDT`],
          ]} />
        </div>
      </details>
    </li>
  );
}

function Activity({ events, now, onAll }) {
  const known = useRef(null);
  known.current ??= new Set(events.map((e) => e.key)); // what was there when the page opened is not news
  return (
    <section>
      <h2>Latest activity</h2>
      {events.length ? (
        <ul className="card feed">
          {events.slice(0, 6).map((e) => (
            <li key={e.key} className={known.current.has(e.key) ? "" : "new"}>
              <span><b>{e.kind} {e.coin}</b><span className="sub">{ago(now - e.at)}</span></span>
              {e.net == null ? <span>Paid {usd(e.amount)}</span> : <strong className={tone(e.net)}>{signed(e.net)}</strong>}
            </li>
          ))}
        </ul>
      ) : <p className="empty">Nothing bought or sold yet.</p>}
      {events.length > 6 && <button className="more" onClick={onAll}>See all trades</button>}
    </section>
  );
}

export function Home({ mode, s, now, status, problem, go }) {
  const closest = s.next[0];
  return (
    <div className="columns">
      <div>
        <Result mode={mode} s={s} now={now} running={status.state === "running"} />
        <Health mode={mode} s={s} status={status} problem={problem} />
      </div>
      <div>
        <section>
          <h2>Holding now {s.open.length > 0 && <span className="count">{s.open.length}</span>}</h2>
          <List first={8} items={s.open.map((t) => <Holding key={t.coin + t.opened} t={t} now={now} />)}
            empty={<>
              Nothing right now.
              {closest && <button className="link" onClick={() => go("next")}>Closest to a buy: {closest.coin}, {Math.max(0, closest.gap * 100).toFixed(2)}% to go</button>}
            </>} />
        </section>
        <Activity events={s.events} now={now} onAll={() => go("trades")} />
      </div>
    </div>
  );
}

/* ---------- Trades ---------- */

function Closed({ t }) {
  return (
    <li>
      <details>
        <summary>
          <b>{t.coin}</b>
          <strong className={tone(t.net)}>{signed(t.net)}</strong>
          <span className="sub">{t.why === "Stop" ? "Stop sold" : "Sold"} <When t={t.closed} /></span>
          <span className="sub end">{pct(t.net / t.bought)}</span>
        </summary>
        <div className="inside">
          <Facts items={[
            ["Paid", `${usd(t.bought)} USDT`], ["Received", `${usd(t.sold)} USDT`],
            ["Before fees", signed(t.result)], ["Fees on real Binance", signed(-FEE * (t.bought + t.sold))],
            ["Held for", span(t.closed - t.opened)], ["Why it sold", WHY[t.why] ?? t.why],
          ]} />
        </div>
      </details>
    </li>
  );
}

export function Trades({ s, now }) {
  const [show, setShow] = useState("all");
  const inBrowser = useInBrowser();
  if (!s.closed.length) {
    return <section><h2>Closed trades</h2><p className="empty">None yet. A trade shows up here once its coin is sold.</p></section>;
  }
  const list = { all: s.closed, won: s.wins, lost: s.losses }[show];
  return (
    <div className="columns">
      <div>
        <section className="card pad">
          <h2>Closed trades, after fees</h2>
          <Facts items={[
            ["Won", `${s.wins.length} of ${s.closed.length}`],
            ["Biggest drop", `${(s.drop * 100).toFixed(2)}%`],
            ["Average win", s.averageWin == null ? "None" : signed(s.averageWin), tone(s.averageWin)],
            ["Average loss", s.averageLoss == null ? "None" : signed(s.averageLoss), tone(s.averageLoss)],
            ["Best", `${s.best.coin} ${signed(s.best.net)}`, tone(s.best.net)],
            ["Worst", `${s.worst.coin} ${signed(s.worst.net)}`, tone(s.worst.net)],
          ]} />
        </section>
        <section className="card pad">
          <h2>Each day</h2>
          {inBrowser ? <Days days={perDay(s.closed, now)} /> : <div style={{ height: 130 }} />}
          <p className="sub">The lower number is how many trades closed that day.</p>
        </section>
      </div>
      <section>
        <Choice label="Show" value={show} onChange={setShow} options={[
          ["all", `All ${s.closed.length}`], ["won", `Won ${s.wins.length}`], ["lost", `Lost ${s.losses.length}`], ["coins", "By coin"],
        ]} />
        {show === "coins"
          ? <List key="coins" first={30} items={s.byCoin.map((c) => (
              <li key={c.coin} className="row">
                <b>{c.coin}</b><strong className={tone(c.net)}>{signed(c.net)}</strong>
                <span className="sub">Won {c.wins} of {c.count}</span>
              </li>
            ))} />
          : <List key={show} empty="None yet." items={list.map((t) => <Closed key={t.coin + t.opened} t={t} />)} />}
      </section>
    </div>
  );
}

/* ---------- Next buys ---------- */

export function Next({ s, candle, paused }) {
  const far = Math.max(...s.next.map((w) => w.gap), 0.001);
  return (
    <section>
      <h2>Next buys</h2>
      <p className="sub">The bot buys when a {candle} candle closes above the buy level. A fuller bar is closer.</p>
      {paused && <p className="alert" role="status">Buying is paused because Bitcoin is below its 20-day average. Sales still work.</p>}
      <List first={30} empty="Coins appear here while the bot runs." items={s.next.map((w) => (
        <li key={w.coin} className="row">
          <b>{w.coin}</b>
          <strong>{w.gap > 0 ? `${(w.gap * 100).toFixed(2)}% to go` : "At buy level"}</strong>
          <span className="sub">Now <Live value={w.price}>{price(w.price)}</Live>, buys above {price(w.buy_above)}</span>
          {w.day != null && <span className="sub end">24 h {pct(w.day)}</span>}
          <span className="track" aria-hidden="true"><i style={{ width: `${Math.max(2, Math.min(100, (1 - w.gap / far) * 100))}%` }} /></span>
        </li>
      ))} />
    </section>
  );
}
