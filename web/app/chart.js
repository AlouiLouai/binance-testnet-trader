"use client";
import { useEffect, useRef, useState } from "react";

const H = 170;
const PAD = { top: 12, right: 8, bottom: 22, left: 8 };

// Bot (after real fees) against simply holding the same coins, both as % since the start.
export default function Chart({ points, pct }) {
  const box = useRef(null);
  const [width, setWidth] = useState(0);
  const [at, setAt] = useState(null);

  useEffect(() => {
    const watch = new ResizeObserver(([e]) => setWidth(e.contentRect.width));
    watch.observe(box.current);
    return () => watch.disconnect();
  }, []);

  const last = points.length - 1;
  const i = at == null ? last : Math.min(at, last);
  const [t0, t1] = [points[0][0], points[last][0]];
  const values = points.flatMap((p) => [p[1], p[2]]).concat(0);
  let [lo, hi] = [Math.min(...values), Math.max(...values)];
  const room = Math.max((hi - lo) * 0.08, 0.0004);
  lo -= room;
  hi += room;
  const x = (t) => PAD.left + ((t - t0) / (t1 - t0 || 1)) * (width - PAD.left - PAD.right);
  const y = (v) => PAD.top + ((hi - v) / (hi - lo)) * (H - PAD.top - PAD.bottom);
  const line = (k) => points.map((p, n) => `${n ? "L" : "M"}${x(p[0]).toFixed(1)},${y(p[k]).toFixed(1)}`).join("");
  const long = t1 - t0 > 86400;
  const clock = (t) =>
    new Date(t * 1000).toLocaleString("en-GB", {
      hour: "2-digit", minute: "2-digit", ...(long && { day: "numeric", month: "short" }),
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
        <span className="key market">Market <b>{pct(points[i][2])}</b></span>
        <time suppressHydrationWarning>{at == null ? "Now" : clock(points[i][0])}</time>
      </figcaption>
      <div
        ref={box} className="plot" tabIndex={0} role="slider" aria-label="Bot and market over time"
        aria-valuemin={0} aria-valuemax={last} aria-valuenow={i}
        aria-valuetext={`Bot ${pct(points[i][1])}, market ${pct(points[i][2])}`}
        onPointerDown={point} onPointerMove={point} onPointerLeave={() => setAt(null)}
        onPointerCancel={() => setAt(null)} onBlur={() => setAt(null)} onKeyDown={keys}
      >
        {width > 0 && (
          <svg width={width} height={H} aria-hidden="true">
            <line className="zero" x1={PAD.left} x2={width - PAD.right} y1={y(0)} y2={y(0)} />
            <text x={width / 2} y={y(0) + 4} textAnchor="middle">Start</text>
            <path className="market" d={line(2)} />
            <path className="bot" d={line(1)} />
            {at != null && <line className="cross" x1={x(points[i][0])} x2={x(points[i][0])} y1={PAD.top} y2={H - PAD.bottom} />}
            <circle className="market" cx={x(points[i][0])} cy={y(points[i][2])} r="4" />
            <circle className="bot" cx={x(points[i][0])} cy={y(points[i][1])} r="4" />
            <text x={PAD.left} y={H - 4}>{clock(t0)}</text>
            <text x={width - PAD.right} y={H - 4} textAnchor="end">{clock(t1)}</text>
          </svg>
        )}
      </div>
    </figure>
  );
}
