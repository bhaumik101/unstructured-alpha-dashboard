'use client';

// The landing page's hero: a live Portfolio X-ray. It opens on a starter mix
// with real readings; a visitor can switch mixes or add a ticker and see the
// mix's economic fingerprint at once, then open the full X-ray (weights,
// balancing) or the app's report. Reads /xray.json (proxied to the SEO
// service). Until the feed arrives, or if it cannot be read, the hero shows
// the static example it replaces -- never invented numbers.

import { useEffect, useState, type ReactNode } from 'react';
import { AMOUNTS, biggest, blend, dollars, known, money, type XrayFeed } from './blend';
import { pct } from './LiveMovers';

const APP_URL = "https://app.unstructuredalpha.com";
// Same starter mixes as /xray (utils/xray_page.py PRESETS; a test keeps them in step).
// In ./presets so the server page can render the hero with their readings.
export { PRESETS } from './presets';
import { PRESETS } from './presets';
const MAX = 12;

// The first time a visitor uses the hero (a mix, an add, a remove), once per
// page load: a page view says they arrived, this says they did something.
// Same relay and allowlist as the landing's other events (seo/track_api.py).
let heroUsed = false;
export function recordHeroUse() {
  if (heroUsed) return;
  heroUsed = true;
  try {
    const internal = (window as unknown as { __uaInternal?: boolean }).__uaInternal || undefined;
    const body = JSON.stringify({ event: "tool_used", page: "Landing", tool: "hero_xray", internal });
    if (navigator.sendBeacon) navigator.sendBeacon("/api/track", new Blob([body], { type: "application/json" }));
    else void fetch("/api/track", { method: "POST", headers: { "Content-Type": "application/json" }, body, keepalive: true });
  } catch {
    // Measurement must never get in the visitor's way.
  }
}

function lower(label: string): string {
  return label.startsWith("U.S.") ? label : label.charAt(0).toLowerCase() + label.slice(1);
}

export default function HeroXray({ fallback, initial = null }: { fallback: ReactNode; initial?: XrayFeed | null }) {
  // `initial`: the starter mixes' readings, rendered on the server; the full feed (every
  // ticker a visitor might add) follows in the background.
  const [feed, setFeed] = useState<XrayFeed | null>(initial);
  const [held, setHeld] = useState<string[]>(PRESETS[0][1]);
  const [preset, setPreset] = useState<string>(PRESETS[0][0]);
  const [entry, setEntry] = useState("");
  const [say, setSay] = useState("");
  const [amount, setAmount] = useState<number>(AMOUNTS[0]);

  useEffect(() => {
    let live = true;
    fetch('/xray.json')
      .then((r) => (r.ok ? r.json() : null))
      .then((d: XrayFeed | null) => {
        if (live && d && d.s && Object.keys(d.s).length) setFeed((cur) => (cur ? { ...d, s: { ...cur.s, ...d.s } } : d));
      })
      .catch(() => { /* the static example stays */ });
    return () => { live = false; };
  }, []);

  if (!feed) return <>{fallback}</>;
  const mix = held.filter((t) => known(feed, t));
  const rows = blend(feed, mix);
  const top = biggest(rows);
  const scale = Math.max(0.25, ...rows.filter((r) => r.ok).map((r) => Math.abs(r.value)));
  const share = mix.map((t) => `${t}:${Math.round(1000 / mix.length) / 10}`).join(',');

  function add() {
    const t = entry.trim().toUpperCase().replace(/^\$/, '');
    setEntry('');
    if (!t) return;
    if (!known(feed!, t)) { setSay(`${t} is not on record yet.`); return; }
    if (held.includes(t)) { setSay(`${t} is already in the mix.`); return; }
    if (held.length >= MAX) { setSay(`Up to ${MAX} here; the full X-ray takes more.`); return; }
    setHeld([...held, t]); setPreset(''); setSay(`${t} added.`); recordHeroUse();
  }

  return (
    <div className="lp-xr" aria-labelledby="lp-xr-title">
      <div className="lp-xr-top">
        <p className="lp-xr-eyebrow" id="lp-xr-title">Live portfolio X-ray · equal weight</p>
        <label className="lp-xr-amount">
          <span>On</span>
          <select value={amount} aria-label="Portfolio size for the dollar figures"
                  onChange={(e) => { setAmount(Number(e.target.value)); recordHeroUse(); }}>
            {AMOUNTS.map((a) => <option key={a} value={a}>{money(a)}</option>)}
          </select>
        </label>
      </div>
      <div className="lp-xr-presets" role="group" aria-label="Starter mixes">
        {PRESETS.map(([name, ts]) => (
          <button key={name} type="button" aria-pressed={preset === name}
                  onClick={() => { setHeld(ts); setPreset(name); setSay(`${name}: ${ts.join(', ')}.`); recordHeroUse(); }}>{name}</button>
        ))}
      </div>
      <ul className="lp-xr-held" aria-label="Holdings, equal weight">
        {mix.map((t) => (
          <li key={t}>{t}
            <button type="button" aria-label={`Remove ${t}`}
                    onClick={() => { setHeld(held.filter((u) => u !== t)); setPreset(''); setSay(`${t} removed.`); recordHeroUse(); }}>×</button>
          </li>
        ))}
        <li className="lp-xr-add">
          <form onSubmit={(e) => { e.preventDefault(); add(); }}>
            <label htmlFor="lp-xr-q" className="sr-only">Add a ticker</label>
            <input id="lp-xr-q" value={entry} onChange={(e) => setEntry(e.target.value)} placeholder="+ ticker"
                   autoComplete="off" spellCheck={false} maxLength={8} />
          </form>
        </li>
      </ul>
      <p className="lp-xr-say" aria-live="polite">{say}</p>
      {top ? (
        <p className="lp-xr-head">
          Biggest driver: <b>{lower(top.label)}</b>. In weeks when {top.phrase}, this mix has typically
          moved <b>{pct(top.value)}</b> beyond the market: about <b>{dollars(top.value, amount)}</b> on {money(amount)}.
        </p>
      ) : <p className="lp-xr-head">Add a holding to see its fingerprint.</p>}
      <ul className="lp-xr-bars">
        {rows.map((r) => {
          const w = r.ok ? (50 * Math.abs(r.value)) / scale : 0;
          return (
            <li key={r.key}>
              <span>{r.label}</span>
              <span className="lp-xr-track" aria-hidden="true">
                {r.ok && <i className={r.value >= 0 ? 'up' : 'down'}
                            style={r.value >= 0 ? { left: '50%', width: `${w.toFixed(1)}%` }
                                                : { left: `${(50 - w).toFixed(1)}%`, width: `${w.toFixed(1)}%` }} />}
              </span>
              <b>{r.ok ? pct(r.value) : '—'}</b>
              <b className="lp-xr-usd">{r.ok ? dollars(r.value, amount) : '—'}</b>
            </li>
          );
        })}
      </ul>
      <p className="lp-xr-note">
        Equal weight. Each figure: the mix&rsquo;s typical weekly move beyond the stock market when that force
        moved by its standard amount, over three years, and the same move in dollars on {money(amount)}.
        Past, not a forecast.
      </p>
      <div className="lp-xr-actions">
        <a className="lp-btn lp-btn-primary lp-btn-sm" href={`/xray#p=${share}`}>Balance it, set weights →</a>
        <a className="lp-btn lp-btn-secondary lp-btn-sm"
           href={`${APP_URL}/?h=${encodeURIComponent(share)}&utm_source=landing&utm_medium=owned&utm_content=hero_xray`}>
          Full report, free</a>
      </div>
    </div>
  );
}
