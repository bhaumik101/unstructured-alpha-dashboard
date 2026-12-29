'use client';

// The hero, and the page's two other live pieces. All three run the app's own engine on real
// prices, so the page can't promise something the product doesn't do.

import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { mount } from './crash/crash-stage.js';
import { CRASHES, crashNumber, lossPath, orders, worst } from './crash/crash-engine.js';
import { DATES, STOCKS } from './crashData';

const APP_URL = 'https://app.unstructuredalpha.com';
const START = ['NVDA', 'AAPL', 'AMZN', 'SPY', 'KO'];
const AMOUNTS = [10_000, 50_000, 250_000];
const MAX = 10;

type Pos = { t: string; value: number; r: Record<string, number[]> };
type Scene = { works(): boolean; five(s: object[], limit: number, note: string): void; view(v: string): void; destroy(): void };
const nums = (s: string) => s.split(' ').map((x) => Number(x) / 1000);
const BY = Object.fromEntries(STOCKS.map((s) => [s.t, { ...s, r: Object.fromEntries(Object.entries(s.c).map(([k, v]) => [k, nums(v)])) }]));
const dates = Object.fromEntries(Object.entries(DATES).map(([k, v]) =>
  [k, v.split(' ').map((d) => `20${d.slice(0, 2)}-${d.slice(2, 4)}-${d.slice(4)}`)]));
const usd = (v: number) => `$${Math.round(v).toLocaleString('en-US')}`;

function build(held: string[], amount: number): Pos[] {
  return held.map((t) => ({ t, value: amount / held.length, r: BY[t].r }));
}

let used = false;
function recordUse() {
  if (used) return;
  used = true;
  try {
    const internal = (window as unknown as { __uaInternal?: boolean }).__uaInternal || undefined;
    const body = JSON.stringify({ event: 'tool_used', page: 'Landing', tool: 'crash_lab', internal });
    if (navigator.sendBeacon) navigator.sendBeacon('/api/track', new Blob([body], { type: 'application/json' }));
    else void fetch('/api/track', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body, keepalive: true });
  } catch {
    // Measurement must never get in the visitor's way.
  }
}

export default function CrashLab({ onOpen, children }: { onOpen: () => void; children: ReactNode }) {
  const [held, setHeld] = useState(START);
  const [amount, setAmount] = useState(50_000);
  const host = useRef<HTMLDivElement>(null);
  const stage = useRef<{ update(p: object): void; destroy(): void } | null>(null);
  const positions = useMemo(() => build(held, amount), [held, amount]);
  const first = useRef(positions);

  useEffect(() => {
    if (!host.current) return;
    const wide = (w: number) => w > 900;
    stage.current = mount(host.current, {
      positions: first.current, cash: 0, dates, market: BY.SPY.r, limitPct: 0.25, wait: true,
      scene: () => import('./crash/crash-3d.js'),
      view: { shift: (w: number) => (wide(w) ? [0.15, 0.09] : [0, 0.07]), zoom: 1.24 },
    });
    return () => { stage.current?.destroy(); stage.current = null; };
  }, []);
  useEffect(() => { if (positions !== first.current) stage.current?.update({ positions }); }, [positions]);

  const n = crashNumber(positions);
  const year = n && CRASHES.find((c) => c.key === n.key)?.year;
  const share = held.map((t) => `${t}:${(100 / held.length).toFixed(1)}`).join(',');
  const toggle = (t: string) => {
    recordUse();
    setHeld((h) => (h.includes(t) ? (h.length > 1 ? h.filter((x) => x !== t) : h) : h.length < MAX ? [...h, t] : h));
  };

  return (
    <div className="cl">
      <div className="cl-front">
        {children}
        <div className="cl-chips" role="group" aria-label="What do you own?">
          {STOCKS.map((s) => (
            <button key={s.t} type="button" aria-pressed={held.includes(s.t)} title={s.name} aria-label={s.name} onClick={() => toggle(s.t)}>{s.t}</button>
          ))}
        </div>
        <div className="cl-amt" role="group" aria-label="How much do you have invested?">
          {AMOUNTS.map((a) => (
            <button key={a} type="button" aria-pressed={a === amount} onClick={() => { recordUse(); setAmount(a); }}>${a.toLocaleString('en-US')}</button>
          ))}
        </div>
      </div>
      <div className="cl-stage" ref={host} suppressHydrationWarning>
        {n && <p className="cl-wait">In {year}, this mix lost ${Math.round(n.loss).toLocaleString('en-US')} of ${amount.toLocaleString('en-US')}.</p>}
      </div>
      <div className="cl-next">
        <a className="lab-btn" onClick={onOpen}
           href={`${APP_URL}/desk?h=${encodeURIComponent(share)}&amount=${amount}&utm_source=marketing_landing&utm_medium=owned&utm_campaign=crash_test&utm_content=hero_own`}>
          Crash my real portfolio</a>
        <p>Free. No account. Real prices with dividends, split evenly here; your own share counts in the app.</p>
      </div>
    </div>
  );
}

/** The whole account through all five crashes, before and after the trades, under one glass limit. */
export function FiveCrashes() {
  const [fixed, setFixed] = useState(false);
  const [flat, setFlat] = useState(false);
  const host = useRef<HTMLDivElement>(null);
  const scene = useRef<Scene | null>(null);
  const { before, after, limit, n } = useMemo(() => {
    const ps = build(START, 50_000), key = crashNumber(ps)!.key, lim = 12_500;
    const o = orders(ps, key, lim, 'fewest');
    const series = (x: Pos[]) => CRASHES.map((c) => {
      const w = worst(x, c.key).loss;
      return { year: c.year, path: lossPath(x, c.key).map((l: number) => 1 - l / 50_000), note: `−${usd(w)}` };
    });
    return { before: series(ps), after: series(o.after), limit: lim, n: o.orders.length };
  }, []);

  useEffect(() => {
    let gone = false, t = 0;
    const el = host.current;
    if (!el) return;
    if (!document.createElement('canvas').getContext('webgl2')) { const id = window.setTimeout(() => setFlat(true)); return () => window.clearTimeout(id); }
    const io = new IntersectionObserver(([e]) => {
      if (!e.isIntersecting) return;
      io.disconnect();
      import('./crash/crash-3d.js').then((m) => {
        if (gone) return;
        const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        scene.current = m.createScene(el, { still, market: false }) as Scene;
        scene.current.view('five');
        scene.current.five(before, limit / 50_000, usd(limit));
        if (!scene.current.works()) { scene.current.destroy(); scene.current = null; setFlat(true); return; }
        t = window.setTimeout(() => setFixed(true), 4200);
      }).catch(() => {});
    }, { rootMargin: '200px' });
    io.observe(el);
    return () => { gone = true; window.clearTimeout(t); io.disconnect(); scene.current?.destroy(); scene.current = null; };
  }, [before, limit]);
  useEffect(() => { scene.current?.five(fixed ? after : before, limit / 50_000, usd(limit)); }, [fixed, before, after, limit]);

  return (
    <div className="fv">
      <div className="fv-room" ref={host} hidden={flat} />
      <table className={flat ? 'fv-flat' : 'sr-only'}><caption>Most lost in each crash</caption><tbody>
        {before.map((b, i) => <tr key={b.year}><th scope="row">{b.year}</th><td>before {b.note}</td><td>after {after[i].note}</td></tr>)}
      </tbody></table>
      <div className="cs-see fv-see" hidden={flat} role="group" aria-label="Before or after the trades">
        <button type="button" aria-pressed={!fixed} onClick={() => setFixed(false)}>Before</button>
        <button type="button" aria-pressed={fixed} onClick={() => setFixed(true)}>After {n} trades</button>
      </div>
    </div>
  );
}

/** Why the number needs watching: one stock grows, nothing is bought, and the limit breaks. */
export function Drift() {
  const [grow, setGrow] = useState(0);
  const start = useMemo(() => build(START, 50_000), []);
  const ps = start.map((p) => (p.t === 'NVDA' ? { ...p, value: p.value * (1 + grow / 100) } : p));
  const num = crashNumber(ps)!, limit = 30_000, over = num.loss > limit;
  const year = CRASHES.find((c) => c.key === num.key)!.year;
  const fix = over ? orders(ps, num.key, limit, 'fewest') : null;
  return (
    <div className="dr">
      <div className="dr-glass">
        <label className="dr-q"><span>NVIDIA goes up</span><b>{grow}%</b>
          <input type="range" min={0} max={150} step={5} value={grow} onChange={(e) => { recordUse(); setGrow(Number(e.target.value)); }} /></label>
        <p className="dr-l">Crash number</p>
        <p className={`dr-n${over ? ' is-over' : ''}`}>−{usd(num.loss)}</p>
        <div className="dr-bar" aria-hidden="true"><i style={{ width: `${Math.min(100, (num.loss / 42_000) * 100)}%` }} className={over ? 'is-over' : ''} /><s style={{ left: `${(limit / 42_000) * 100}%` }} /></div>
        <p className="dr-s">{over ? `Over the ${usd(limit)} limit.` : `Limit ${usd(limit)}. ${usd(limit - num.loss)} of room left.`}</p>
      </div>
      <div className={`dr-mail${over ? ' is-in' : ''}`} aria-live="polite">
        {over && fix ? (
          <><p><b>Your {year} crash loss is {usd(num.loss)}, over your {usd(limit)} limit</b></p>
            <p>Sell {fix.orders.map((o: { t: string; dollars: number }) => `${usd(o.dollars)} of ${o.t}`).join(' and ')}. After that, the same crash costs {usd(fix.loss)}.</p></>
        ) : <p>No email today. Drag NVIDIA up and see when one arrives.</p>}
      </div>
    </div>
  );
}
