"use client";
import { useEffect, useRef, useState } from "react";
import { Choice, pct, price, signed, usd } from "./parts";

function useWidth() {
  const box = useRef(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const watch = new ResizeObserver(([e]) => setWidth(e.contentRect.width));
    watch.observe(box.current);
    return () => watch.disconnect();
  }, []);
  return [box, width];
}

const path = (points) => points.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join("");

const H = 180;
const PAD = { top: 14, right: 6, bottom: 22, left: 6 };

// The bot after real fees against simply holding the same coins, both as change since the start.
export function Performance({ all, recent, live }) {
  const [box, width] = useWidth();
  const [range, setRange] = useState("all");
  const [at, setAt] = useState(null);
  const canZoom = recent.length >= 150 && all[0][0] < recent[0][0];
  const saved = range === "recent" && canZoom ? recent : all;
  const points = live[0] > saved.at(-1)[0] ? [...saved, live] : saved;

  const last = points.length - 1;
  const i = at == null ? last : Math.min(at, last);
  const [t0, t1] = [points[0][0], points[last][0]];
  const values = points.flatMap((p) => [p[1], p[2]]);
  if (saved === all) values.push(0);
  let [lo, hi] = [Math.min(...values), Math.max(...values)];
  const room = Math.max((hi - lo) * 0.08, 0.0003);
  lo -= room;
  hi += room;
  const x = (t) => PAD.left + ((t - t0) / (t1 - t0 || 1)) * (width - PAD.left - PAD.right);
  const y = (v) => PAD.top + ((hi - v) / (hi - lo)) * (H - PAD.top - PAD.bottom);
  const clock = (t) =>
    new Date(t * 1000).toLocaleString("en-GB", {
      hour: "2-digit", minute: "2-digit", ...(t1 - t0 > 43200 && { day: "numeric", month: "short" }),
    });

  const point = (e) => {
    const px = e.clientX - box.current.getBoundingClientRect().left;
    let best = 0;
    points.forEach((p, n) => {
      if (Math.abs(x(p[0]) - px) < Math.abs(x(points[best][0]) - px)) best = n;
    });
    setAt(best);
  };
  const keys = (e) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!step) return;
    e.preventDefault();
    setAt(Math.max(0, Math.min(last, i + step)));
  };

  return (
    <figure className="chart">
      <figcaption>
        <span className="key bot">Bot <b>{pct(points[i][1])}</b></span>
        <span className="key hold">Just holding <b>{pct(points[i][2])}</b></span>
        {at != null && <time>{clock(points[i][0])}</time>}
      </figcaption>
      <div
        ref={box} className="plot" style={{ height: H }} tabIndex={0} role="slider"
        aria-label="Bot compared with just holding the coins, over time"
        aria-valuemin={0} aria-valuemax={last} aria-valuenow={i}
        aria-valuetext={`Bot ${pct(points[i][1])}, just holding ${pct(points[i][2])}`}
        onPointerDown={point} onPointerMove={point} onPointerLeave={() => setAt(null)}
        onPointerCancel={() => setAt(null)} onBlur={() => setAt(null)} onKeyDown={keys}
      >
        {width > 0 && (
          <svg width={width} height={H} aria-hidden="true">
            {lo < 0 && hi > 0 && (
              <>
                <line x1={PAD.left} x2={width - PAD.right} y1={y(0)} y2={y(0)} />
                <text x={width / 2} y={y(0) + 4} textAnchor="middle">Start</text>
              </>
            )}
            <path className="hold" d={path(points.map((p) => [x(p[0]), y(p[2])]))} />
            <path className="bot" d={path(points.map((p) => [x(p[0]), y(p[1])]))} />
            {at != null && <line className="cross" x1={x(points[i][0])} x2={x(points[i][0])} y1={PAD.top} y2={H - PAD.bottom} />}
            <circle className="hold" cx={x(points[i][0])} cy={y(points[i][2])} r="4" />
            {at == null && <circle className="pulse" cx={x(points[i][0])} cy={y(points[i][1])} r="4" />}
            <circle className="bot" cx={x(points[i][0])} cy={y(points[i][1])} r="4" />
            <text x={PAD.left} y={H - 4}>{clock(t0)}</text>
            <text x={width - PAD.right} y={H - 4} textAnchor="end">Now</text>
          </svg>
        )}
      </div>
      {canZoom && (
        <Choice label="Period" value={range} onChange={setRange} options={[["recent", "Last 3 hours"], ["all", "Since the start"]]} />
      )}
    </figure>
  );
}

// One coin's recent prices, with the price paid and the stop.
export function Spark({ values, entry, stop }) {
  const [box, width] = useWidth();
  const h = 96;
  const marks = [["Paid", entry], stop && ["Stop", stop]].filter(Boolean);
  const every = [...values, ...marks.map((m) => m[1])];
  const [lo, hi] = [Math.min(...every), Math.max(...every)];
  const right = width - 92;
  const x = (i) => (i / (values.length - 1)) * (right - 6);
  const y = (v) => 10 + ((hi - v) / (hi - lo || 1)) * (h - 20);
  // Keep the two labels readable when their levels are close together.
  const labels = marks.map(([name, v]) => ({ name, v, y: y(v) }));
  if (labels.length > 1 && labels[1].y - labels[0].y < 15) {
    const mid = Math.min(h - 13, Math.max(13, (labels[0].y + labels[1].y) / 2));
    labels[0].y = mid - 7.5;
    labels[1].y = mid + 7.5;
  }
  return (
    <div ref={box} className="plot spark" style={{ height: h }}>
      {width > 0 && (
        <svg width={width} height={h} role="img" aria-label={`Recent price, from ${price(values[0])} to ${price(values.at(-1))}`}>
          {labels.map(({ name, v, y: at }) => (
            <g key={name} className={name.toLowerCase()}>
              <line x1={0} x2={right} y1={y(v)} y2={y(v)} />
              <text x={right + 6} y={at + 4}>{name} {price(v)}</text>
            </g>
          ))}
          <path className="bot" d={path(values.map((v, i) => [x(i), y(v)]))} />
          <circle className="bot" cx={x(values.length - 1)} cy={y(values.at(-1))} r="4" />
        </svg>
      )}
    </div>
  );
}

// Profit or loss of the trades closed on each day.
export function Days({ days }) {
  const most = Math.max(...days.map((d) => Math.abs(d.net)), 0.01);
  const above = days.some((d) => d.net > 0.005);
  const below = days.some((d) => d.net < -0.005);
  const half = above && below ? 44 : 72;
  return (
    <ol className="days" style={{ "--above": `${above ? half : 0}px`, "--below": `${below ? half : 0}px` }}>
      {days.map((d) => {
        const size = `${Math.max(2, (Math.abs(d.net) / most) * half)}px`;
        const name = d.date.toLocaleDateString("en-GB", { weekday: "short" });
        return (
          <li key={d.id} title={`${d.count} trades, ${signed(d.net)} USDT`}>
            <span className="value">{d.count ? (Math.abs(d.net) >= 100 ? signed(Math.round(d.net)).slice(0, -3) : signed(d.net)) : ""}</span>
            <span className="bars" aria-hidden="true">
              <i className="gain" style={{ height: d.net > 0.005 ? size : 0 }} />
              <i className="loss" style={{ height: d.net < -0.005 ? size : 0 }} />
            </span>
            <span className="name">{name}</span>
            <span className="count">{d.count}<span className="hidden"> trades, {usd(d.net)} USDT</span></span>
          </li>
        );
      })}
    </ol>
  );
}
