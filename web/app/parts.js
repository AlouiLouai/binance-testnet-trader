"use client";
import { useState, useSyncExternalStore } from "react";

export const usd = (n) => n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const signed = (n) => (Math.abs(n) < 0.005 ? "0.00" : (n > 0 ? "+" : "−") + usd(Math.abs(n)));
export const price = (n) => n.toLocaleString("en-US", { maximumSignificantDigits: n >= 1000 ? 7 : 4 });
export const pct = (n) => (n > 0.00005 ? "+" : n < -0.00005 ? "−" : "") + Math.abs(n * 100).toFixed(2) + "%";
export const tone = (n) => (n == null || Math.abs(n) < 0.005 ? "" : n > 0 ? "up" : "down");

export function span(s) {
  if (s < 60) return `${Math.max(0, Math.round(s))} s`;
  if (s < 5400) return `${Math.round(s / 60)} min`;
  if (s < 172800) return `${Math.round(s / 3600)} h`;
  return `${Math.round(s / 86400)} days`;
}
export const ago = (s) => (s < 60 ? "just now" : `${span(s)} ago`);

// Dates depend on the viewer's clock, which the server does not know: they appear once the page runs in the browser.
const never = () => () => {};
export const useInBrowser = () => useSyncExternalStore(never, () => true, () => false);

export const stamp = (t) =>
  new Date(t * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
export function When({ t }) {
  return <time>{useInBrowser() ? stamp(t) : ""}</time>;
}

// Tints a number for a moment when it moves.
export function Live({ value, children }) {
  const [seen, setSeen] = useState({ value, turn: 0, move: "" });
  if (value !== seen.value) setSeen({ value, turn: seen.turn + 1, move: value > seen.value ? "rise" : "fall" });
  return <span key={seen.turn} className={`live ${seen.move}`}>{children}</span>;
}

export function Icon({ name }) {
  const paths = {
    home: "M4 17l5-6 4 3 7-8", trades: "M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01",
    next: "M12 3v3M12 18v3M3 12h3M18 12h3M12 8a4 4 0 100 8 4 4 0 000-8z",
    ok: "M5 12.5l4.5 4.5L19 7.5", bad: "M12 6v8M12 18h.01",
  };
  return <svg className="icon" viewBox="0 0 24 24" aria-hidden="true"><path d={paths[name]} /></svg>;
}

export function Facts({ items }) {
  return (
    <dl className="facts">
      {items.filter(Boolean).map(([label, value, className]) => (
        <div key={label}><dt>{label}</dt><dd className={className}>{value}</dd></div>
      ))}
    </dl>
  );
}

export function List({ items, first = 12, empty }) {
  const [shown, setShown] = useState(first);
  if (!items.length) return <div className="empty">{empty}</div>;
  return (
    <>
      <ul className="card">{items.slice(0, shown)}</ul>
      {items.length > shown && (
        <button className="more" onClick={() => setShown(shown + 30)}>Show more ({items.length - shown} left)</button>
      )}
    </>
  );
}

export function Choice({ label, options, value, onChange }) {
  return (
    <div className="choice" role="group" aria-label={label}>
      {options.map(([key, text]) => (
        <button key={key} aria-pressed={key === value} onClick={() => onChange(key)}>{text}</button>
      ))}
    </div>
  );
}
