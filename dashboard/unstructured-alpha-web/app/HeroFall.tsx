'use client';

// The front of the site: one scene, the whole tab, and scrolling is the crash. The numbers are the
// app's own engine on real closes; the words on top are the page's real heading, so it reads and
// indexes the same with no WebGL at all.

import { useEffect, useMemo, useRef, useState } from 'react';
import { lossPath, orders, worst } from './crash/crash-engine.js';
import { DATES, STOCKS } from './crashData';

const HELD: Record<string, number> = { NVDA: 24, AMZN: 15, AAPL: 13, SPY: 12, JPM: 11, DIS: 8, KO: 7, COST: 5, GLD: 5 };
const TOTAL = 50_000, KEY = 'y08', LIMIT = 12_500;
const usd = (v: number) => `\u2060$${Math.round(Math.abs(v)).toLocaleString('en-US')}`;
const nums = (s: string) => s.split(' ').map((x) => Number(x) / 1000);
const at = (a: number[], x: number) => { const i = Math.min(a.length - 1, Math.floor(x)); return a[i] + (a[Math.min(a.length - 1, i + 1)] - a[i]) * (x - i); };
const clamp = (x: number) => Math.min(1, Math.max(0, x));
type Row = { t: string; v: number; v0: number; h: number; cash?: boolean; note: string };
type Scene = { city(r: Row[], m: number | null): void; pose(a: number, e: number, z: number, k: number, side?: number): void; works(): boolean; destroy(): void };

export default function HeroFall({ onOpen }: { onOpen: () => void }) {
  const track = useRef<HTMLElement>(null), room = useRef<HTMLDivElement>(null), h1 = useRef<HTMLHeadingElement>(null);
  const num = useRef<HTMLParagraphElement>(null), when = useRef<HTMLParagraphElement>(null), scene = useRef<Scene | null>(null);
  const [phase, setPhase] = useState(0);
  const [live, setLive] = useState(false);

  const d = useMemo(() => {
    const ps = Object.entries(HELD).map(([t, w]) => ({ t, value: (TOTAL * w) / 100, r: { [KEY]: nums(STOCKS.find((s) => s.t === t)!.c[KEY]) } }));
    const o = orders(ps, KEY, LIMIT, 'fewest'), w = worst(ps, KEY);
    const dates = DATES[KEY].split(' ').map((x) => new Date(`20${x.slice(0, 2)}-${x.slice(2, 4)}-${x.slice(4)}T12:00:00Z`));
    return { ps, after: o.after as typeof ps, orders: o.orders as { t: string; dollars: number }[], sold: o.sold, day: w.day, loss: w.loss, kept: o.loss,
      before: lossPath(ps, KEY), then: lossPath(o.after, KEY), dates, market: nums(STOCKS.find((s) => s.t === 'SPY')!.c[KEY]) };
  }, []);

  useEffect(() => {
    const el = track.current, box = room.current;
    if (!el || !box) return;
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const theme = document.querySelector('meta[name="theme-color"]'), title = document.title;
    let gone = false, raf = 0, last = -1;
    const read = () => {
      raf = 0;
      const p = clamp(-el.getBoundingClientRect().top / Math.max(1, el.offsetHeight - window.innerHeight));
      if (Math.abs(p - last) < 0.0004) return;
      last = p;
      const fall = clamp((p - 0.06) / 0.52), day = fall * d.day, fixed = p > 0.7;
      const ps = fixed ? d.after : d.ps, loss = at(fixed ? d.then : d.before, day);
      const rows: Row[] = ps.filter((x) => x.value > 1).map((x) => {
        const h = at(x.r[KEY], day), c = Math.round((h - 1) * 100);
        return { t: x.t, v: x.value, v0: TOTAL * HELD[x.t] / 100, h, note: day < 0.05 ? '' : `${c >= 0 ? '+' : '−'}${Math.abs(c)}%` };
      });
      if (fixed) rows.push({ t: 'Cash', v: d.sold, v0: d.sold, h: 1, cash: true, note: usd(d.sold) });
      const k = fixed ? 0 : clamp(loss / d.loss);
      if (scene.current) {
        scene.current.city(rows, day < 0.05 ? null : at(d.market, day));
        scene.current.pose(0.42 + p * 1.5, 0.3 + Math.sin(p * Math.PI) * 0.2, 1.02 - 0.1 * Math.sin(p * Math.PI), k, window.innerWidth > 900 ? 2.5 * clamp(fall * 4) : 0);
      }
      if (num.current) num.current.textContent = loss > 1 ? `−${usd(loss)}` : usd(loss);
      if (when.current) when.current.textContent = d.dates[Math.round(day)].toLocaleDateString('en-US', { month: 'long', year: 'numeric', timeZone: 'UTC' });
      setPhase(fixed ? 2 : fall > 0.015 ? 1 : 0);
      // The browser's own tab joins in: its colour where the browser allows it, and the falling number.
      theme?.setAttribute('content', k > 0.35 ? '#1c0803' : '#05070c');
      document.title = fall > 0.015 && p < 0.995 ? `−${Math.round((loss / TOTAL) * 100)}% in 2008 | Unstructured Alpha` : title;
    };
    const on = () => { if (!raf) raf = requestAnimationFrame(read); };
    window.addEventListener('scroll', on, { passive: true }); window.addEventListener('resize', on);
    read();
    if (document.createElement('canvas').getContext('webgl2')) {
      import('./crash/crash-3d.js').then(async (m) => {
        await document.fonts.load('850 100px Archivo').catch(() => {});
        if (gone) return;
        scene.current = m.createScene(box, { still, zoom: 1.02, title: h1.current, shift: (w: number) => (w > 900 ? [0.02, 0.17] : [0, 0.08]),
          onLost: () => { scene.current = null; setLive(false); } }) as unknown as Scene;
        (box as unknown as { __scene: Scene }).__scene = scene.current;
        last = -1; read();
        // The real heading only steps aside for one that is on the screen.
        if (scene.current && !scene.current.works()) { scene.current.destroy(); scene.current = null; return; }
        setLive(!!scene.current);
      }).catch(() => {});
    }
    return () => { gone = true; cancelAnimationFrame(raf); window.removeEventListener('scroll', on); window.removeEventListener('resize', on); document.title = title; scene.current?.destroy(); scene.current = null; };
  }, [d]);

  const crash = () => {                                   // the button is the scroll, played for you
    const el = track.current; if (!el) return;
    const from = window.scrollY, to = el.offsetTop + (el.offsetHeight - window.innerHeight) * 0.6, t0 = performance.now(), ms = 5200;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) { window.scrollTo(0, to); return; }
    let stop = false; const halt = () => { stop = true; };
    window.addEventListener('wheel', halt, { once: true, passive: true }); window.addEventListener('touchstart', halt, { once: true, passive: true });
    const step = (t: number) => { if (stop) return; const u = clamp((t - t0) / ms), e = u < 0.5 ? 2 * u * u : 1 - ((-2 * u + 2) ** 2) / 2; window.scrollTo(0, from + (to - from) * e); if (u < 1) requestAnimationFrame(step); };
    requestAnimationFrame(step);
  };
  const names = d.orders.map((o) => STOCKS.find((s) => s.t === o.t)!.name);

  return (
    <section className={`hf${live ? ' is-live' : ''}`} ref={track} data-phase={phase}>
      <div className="hf-pin">
        <div className="hf-room" ref={room} />
        <h1 ref={h1}>Crash your<br />portfolio.</h1>
        <div className="hf-foot">
          <div className="hf-say">
            <div aria-hidden={phase !== 0} className={phase === 0 ? 'is-on' : ''}><p className="hf-lead">Break what you own with a real crash. Then get the trades that keep the loss inside your limit.</p></div>
            <div aria-hidden={phase === 0} className={phase > 0 ? 'is-on' : ''}>
              <p className="hf-when" ref={when}>October 2007</p>
              <p className="hf-num" ref={num}>$0</p>
              <p className="hf-lead">{phase === 2
                ? `The same crash, after selling ${names.slice(0, -1).join(', ')}${names.length > 1 ? ' and some ' : ''}${names[names.length - 1]} first. It was −${usd(d.loss)}.`
                : `An example ${usd(TOTAL)} portfolio of today's names, falling at the prices that really happened.`}</p>
              {phase === 2 && <a className="lab-btn hf-try" href="#lab" onClick={onOpen}>Now crash yours</a>}
            </div>
          </div>
          {phase === 0 && <button type="button" className="hf-go" onClick={crash}><span>Crash it</span></button>}
        </div>
      </div>
    </section>
  );
}

/** What $1,000 in each became between the S&P 500's 2007 high and its 2009 low. */
export function Tape() {
  const all = STOCKS.filter((s) => s.c[KEY]).map((s) => ({ t: s.t, name: s.name, v: Number(s.c[KEY].split(' ').pop()) }));
  const list = (dup: boolean) => (
    <ul aria-hidden={dup || undefined}>{all.map((x) => <li key={x.t} className={x.v >= 1000 ? 'up' : ''}>{x.name}<b>{usd(x.v)}</b></li>)}</ul>
  );
  return (
    <div className="tape">
      <p>What $1,000 became between October 9, 2007 and March 9, 2009</p>
      <div className="tape-run">{list(false)}{list(true)}</div>
    </div>
  );
}
