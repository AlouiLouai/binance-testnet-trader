"use client";
import { useEffect, useState } from "react";

// Real prices straight from Binance's public stream (no account, no keys). Falls back to the bot's own data.
export default function useLivePrices(coins) {
  const [prices, setPrices] = useState({});
  const list = [...coins].sort().join(",");

  useEffect(() => {
    if (!list) return;
    let socket, retry, fresh = {}, closed = false;
    const open = () => {
      if (closed || document.hidden || (socket && socket.readyState < 2)) return;
      const streams = list.split(",").map((c) => `${c.toLowerCase()}usdt@miniTicker`).join("/");
      const mine = (socket = new WebSocket(`wss://data-stream.binance.vision/stream?streams=${streams}`));
      mine.onmessage = (e) => {
        const { s, c } = JSON.parse(e.data).data ?? {};
        if (s) fresh[s.slice(0, -4)] = Number(c);
      };
      mine.onclose = () => {
        if (mine !== socket) return;
        fresh = {};
        setPrices({}); // no stream: never show an old price as a live one
        clearTimeout(retry);
        retry = setTimeout(open, 5000);
      };
    };
    const visible = () => (document.hidden ? socket?.close() : open());
    open();
    const paint = setInterval(() => {
      if (Object.keys(fresh).length) {
        const batch = fresh;
        fresh = {};
        setPrices((old) => ({ ...old, ...batch }));
      }
    }, 1000);
    document.addEventListener("visibilitychange", visible);
    return () => {
      closed = true;
      clearInterval(paint);
      clearTimeout(retry);
      document.removeEventListener("visibilitychange", visible);
      socket?.close();
    };
  }, [list]);

  return prices;
}
