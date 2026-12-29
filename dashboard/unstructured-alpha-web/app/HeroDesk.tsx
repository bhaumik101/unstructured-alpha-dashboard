'use client';

// The landing page's hero: the Action Desk in miniature. Drag a limit and the
// order rewrites itself, which is the product in one gesture. The account and
// its prices are an example and say so; the arithmetic is the desk's own rule
// (utils/action_plan.py: shares_to_shed), and a test keeps the two in step.

import { useState } from 'react';

type Holding = { t: string; name: string; shares: number; price: number; fund?: boolean };

// Round example prices, not quotes: nothing here claims to be today's market.
export const EXAMPLE: Holding[] = [
  { t: "NVDA", name: "NVIDIA", shares: 80, price: 200 },
  { t: "VOO", name: "S&P 500 fund", shares: 24, price: 600, fund: true },
  { t: "AAPL", name: "Apple", shares: 40, price: 250 },
  { t: "JPM", name: "JPMorgan", shares: 32, price: 300 },
];
export const DROP = 0.1;

export function sharesToShed(held: number, price: number, excess: number): number {
  if (excess <= 0 || price <= 0 || held <= 0) return 0;
  return Math.min(held, Math.ceil(excess / price - 1e-9));
}

export function plan(cap: number, eventLimit: number) {
  const total = EXAMPLE.reduce((a, h) => a + h.shares * h.price, 0);
  const rows = EXAMPLE.map((h) => {
    const value = h.shares * h.price;
    const size = h.fund ? 0 : sharesToShed(h.shares, h.price, value - (cap / 100) * total);
    const event = h.fund ? 0 : sharesToShed(h.shares, h.price, value - ((eventLimit / 100) * total) / DROP);
    const sell = Math.max(size, event);
    return { ...h, value, weight: (100 * value) / total, sell, why: size >= event ? "size" : "event",
             after: (100 * (value - sell * h.price)) / total, loss: value * DROP, lossAfter: (value - sell * h.price) * DROP };
  });
  return { total, rows, orders: rows.filter((r) => r.sell > 0).sort((a, b) => b.sell * b.price - a.sell * a.price) };
}

const usd = (v: number) => `$${Math.round(v).toLocaleString("en-US")}`;

let used = false;
function recordUse() {
  if (used) return;
  used = true;
  try {
    const internal = (window as unknown as { __uaInternal?: boolean }).__uaInternal || undefined;
    const body = JSON.stringify({ event: "tool_used", page: "Landing", tool: "hero_desk", internal });
    if (navigator.sendBeacon) navigator.sendBeacon("/api/track", new Blob([body], { type: "application/json" }));
    else void fetch("/api/track", { method: "POST", headers: { "Content-Type": "application/json" }, body, keepalive: true });
  } catch {
    // Measurement must never get in the visitor's way.
  }
}

export default function HeroDesk() {
  const [cap, setCap] = useState(20);
  const [ev, setEv] = useState(1.5);
  const p = plan(cap, ev);
  return (
    <figure className="hd" aria-label="Try the desk on an example account">
      <div className="hd-top"><b>Example account</b><span>{usd(p.total)} · example prices</span></div>
      <div className="hd-rules">
        <label>
          <span>Most of my money in one company<b>{cap}%</b></span>
          <input type="range" min={5} max={40} step={1} value={cap} aria-valuetext={`${cap} percent`}
                 onChange={(e) => { setCap(Number(e.target.value)); recordUse(); }} />
        </label>
        <label>
          <span>Most I&rsquo;ll lose if one stock drops 10% on earnings<b>{usd((ev / 100) * p.total)}</b></span>
          <input type="range" min={0.5} max={4} step={0.25} value={ev} aria-valuetext={usd((ev / 100) * p.total)}
                 onChange={(e) => { setEv(Number(e.target.value)); recordUse(); }} />
        </label>
      </div>
      <div className="hd-orders" aria-live="polite">
        {p.orders.length === 0 && (
          <div className="hd-none"><b>Nothing to do.</b><span>Every holding is inside your limits.</span></div>
        )}
        {p.orders.map((o) => (
          <div className="hd-order" key={o.t}>
            <div><b>Sell {o.sell} {o.t}</b><em>{usd(o.sell * o.price)}</em></div>
            <span>{o.why === "size"
              ? <>{o.weight.toFixed(0)}% of the account now, {o.after.toFixed(1)}% after</>
              : <>A 10% drop costs {usd(o.loss)} now, {usd(o.lossAfter)} after</>}</span>
          </div>
        ))}
      </div>
      <figcaption>Drag a limit and the orders change. On the real desk, the size of a bad report comes from each
        company&rsquo;s own past earnings days.</figcaption>
    </figure>
  );
}
