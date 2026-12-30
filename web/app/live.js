"use client";
import { useEffect, useState } from "react";

// Real prices straight from Binance's public stream (no account, no keys): {BTC: {price, day}}, where day is the
// change over 24 hours. Empty when there is no stream; the page then uses the bot's own last prices.
export default function useLivePrices(coins) {
  const [prices, setPrices] = useState({});
  const list = [...coins].sort().join(",");

  useEffect(() => {
    if (!list) return;
    let socket, retry, fresh = {}, over = false;
    const open = () => {
      if (over || document.hidden || (socket && socket.readyState < 2)) return;
      const streams = list.split(",").map((c) => `${c.toLowerCase()}usdt@miniTicker`).join("/");
      const mine = (socket = new WebSocket(`wss://data-stream.binance.vision/stream?streams=${streams}`));
      mine.onmessage = (e) => {
        const { s, c, o } = JSON.parse(e.data).data ?? {};
        if (s) fresh[s.slice(0, -4)] = { price: Number(c), day: Number(c) / Number(o) - 1 };
      };
      mine.onclose = () => {
        if (mine !== socket || over) return;
        fresh = {};
        setPrices({}); // never show an old price as a live one
        clearTimeout(retry);
        retry = setTimeout(open, 5000);
      };
    };
    const visible = () => (document.hidden ? socket?.close() : open());
    open();
    const paint = setInterval(() => {
      if (!Object.keys(fresh).length) return;
      const batch = fresh;
      fresh = {};
      setPrices((old) => ({ ...old, ...batch }));
    }, 1000);
    document.addEventListener("visibilitychange", visible);
    return () => {
      over = true;
      clearInterval(paint);
      clearTimeout(retry);
      document.removeEventListener("visibilitychange", visible);
      socket?.close();
    };
  }, [list]);

  return prices;
}
