'use client';

import { useState, useSyncExternalStore } from 'react';
import { backOn, FIRST, LAST, saleDay, saved } from './dates';

const usd = (n: number) => '$' + Math.round(n).toLocaleString('en-US');
const num = (s: string) => Math.max(0, Number(s.replace(/[^0-9.]/g, '')) || 0);

const still = () => () => undefined;
const useNextSale = () => useSyncExternalStore(still, () => saleDay(new Date()), () => '');

export default function TaxTool({ app }: { app: string }) {
  const [loss, setLoss] = useState('2,000'), [gains, setGains] = useState('0'), [rate, setRate] = useState(22), [picked, setPicked] = useState<string | null>(null);
  // The page is static, so the next trading day is filled in by the browser.
  const next = useNextSale(), sold = picked ?? next;
  const l = num(loss), r = saved(l, num(gains), rate), back = backOn(sold);
  const say = back && new Date(back + 'T00:00:00Z').toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric', timeZone: 'UTC' });
  const go = () => {
    const internal = (window as unknown as { __uaInternal?: boolean }).__uaInternal || undefined;
    try { navigator.sendBeacon('/api/track', new Blob([JSON.stringify({ event: 'app_opened', page: 'Tax loss', action: 'taxes', internal })], { type: 'application/json' })); } catch { /* never block the click */ }
  };
  return (
    <div className="lab-glass tl-tool">
      <div className="tl-in">
        <label>How much you&rsquo;re down on it<input inputMode="decimal" value={loss} onChange={(e) => setLoss(e.target.value)} /></label>
        <label>Day you sell<input type="date" min={FIRST} max={LAST} value={sold} onChange={(e) => setPicked(e.target.value)} /></label>
        <label>Gains you&rsquo;ve taken this year<input inputMode="decimal" value={gains} onChange={(e) => setGains(e.target.value)} /></label>
        <label>Federal rate on your income<select value={rate} onChange={(e) => setRate(Number(e.target.value))}>{[10, 12, 22, 24, 32, 35, 37].map((x) => <option key={x} value={x}>{x}%</option>)}</select></label>
      </div>
      <div className="tl-out" aria-live="polite">
        <p>Less federal tax for {sold.slice(0, 4) || 'the year'}, about</p>
        <p className="tl-n">{usd(r.tax)}</p>
        <p>{r.carry >= 1 ? `${usd(r.carry)} of the loss carries to later years.` : 'All of the loss is used this year.'}</p>
        <p className="tl-day">{say ? <>Buy it back on or after<b>{say}</b></> : 'Pick a trading day in 2026 or 2027.'}</p>
      </div>
      <p className="tl-more"><a className="lab-btn" href={app} onClick={go}>Check everything I own</a><span>Free, no account. See your total, and your biggest swap with the fund to hold and the date.</span></p>
    </div>
  );
}
