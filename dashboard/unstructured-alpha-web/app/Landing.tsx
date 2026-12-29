'use client';

import Link from 'next/link';
import './crash/crash-stage.css';
import './landing.css';
import { useEffect, useRef } from 'react';
import HeroFall, { Tape } from './HeroFall';
import CrashLab, { Drift, FiveCrashes } from './CrashLab';

const APP_URL = "https://app.unstructuredalpha.com";
const SUPPORT = "support@unstructuredalpha.com";

// True once the app service has its SnapTrade keys (docs/BROKER_SETUP.md). Until then the
// page must not sell a connection nobody can make.
const BROKER_LIVE = false;

type AppOpenAction = "nav" | "hero_own" | "taxes" | "free_plan" | "pro_plan" | "closing" | "footer";

function appUrl(path: string, action: AppOpenAction): string {
  const url = new URL(`${APP_URL}${path}`);
  url.searchParams.set("utm_source", "marketing_landing");
  url.searchParams.set("utm_medium", "owned");
  url.searchParams.set("utm_campaign", "crash_test");
  url.searchParams.set("utm_content", action);
  return url.toString();
}

function recordAppOpen(action: AppOpenAction) {
  const internal = (window as unknown as { __uaInternal?: boolean }).__uaInternal || undefined;
  const body = JSON.stringify({ event: "app_opened", page: "Landing", action, internal });
  try {
    if (navigator.sendBeacon) navigator.sendBeacon("/api/track", new Blob([body], { type: "application/json" }));
    else void fetch("/api/track", { method: "POST", headers: { "Content-Type": "application/json" }, body, keepalive: true });
  } catch {
    // Measurement must never block the visitor from entering the product.
  }
}

// Net losses per $100,000 by year: checked weekly, then once in December. The app's copy is
// utils/data/tax_study.json; tests/test_tax_swaps.py fails if the two differ.
const TAX_YEARS: [number, number, number][] = [[16, 6038, 1346], [17, 2779, 1039], [18, 11748, 8262], [19, 2362, 1005], [20, 19560, 4144], [21, 1758, 945], [22, 21785, 14380], [23, 6027, 2240], [24, 5010, 2907], [25, 9237, 3884], [26, 9796, 6132]];
const TAX_TOP = Math.max(...TAX_YEARS.map((y) => y[1]));

const FAQ_ITEMS = [
  { q: "Is this a forecast?",
    a: "No. It replays what really happened to what you own today. The next crash won't match any of these five, and nobody knows when it comes. Seeing five of them tells you how your mix behaves when things break." },
  { q: "Who decides what I should sell?",
    a: "You do. You set the most you could stand to lose, and the arithmetic finds trades that keep a replayed crash inside it. It never picks a stock for you and never trades without you." },
  { q: "What if my stock didn't exist in 2008?",
    a: "It's left out of that crash and named, with the dollars it covers. We don't swap in a lookalike and pretend." },
  { q: "Is this investment advice?",
    a: "No. It is an educational tool that applies limits you choose to holdings you enter. It doesn't know your full circumstances. Selling can mean tax, and cash misses the recovery as well as the crash." },
  { q: "Where do the prices come from?",
    a: "Daily closing prices from Yahoo Finance, adjusted for splits and dividends." },
];

/** Panels pop in as they arrive, and glass catches the light where the pointer is. */
function useGlass() {
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = root.current;
    if (!el || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    el.classList.add('is-live');
    const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add('is-in'); io.unobserve(e.target); } }), { threshold: 0.18 });
    el.querySelectorAll('.pop').forEach((x) => io.observe(x));
    const move = (e: PointerEvent) => {
      const g = (e.target as Element).closest?.('.tilt') as HTMLElement | null;
      el.querySelectorAll<HTMLElement>('.tilt.is-near').forEach((x) => { if (x !== g) { x.classList.remove('is-near'); x.style.removeProperty('--rx'); x.style.removeProperty('--ry'); } });
      if (!g || e.pointerType !== 'mouse') return;
      const b = g.getBoundingClientRect(), x = (e.clientX - b.left) / b.width, y = (e.clientY - b.top) / b.height;
      g.classList.add('is-near');
      g.style.setProperty('--mx', `${x * 100}%`); g.style.setProperty('--my', `${y * 100}%`);
      g.style.setProperty('--rx', `${(0.5 - y) * 7}deg`); g.style.setProperty('--ry', `${(x - 0.5) * 7}deg`);
    };
    el.addEventListener('pointermove', move, { passive: true });
    return () => { io.disconnect(); el.removeEventListener('pointermove', move); };
  }, []);
  return root;
}

/** The bar is part of the page's top edge, and turns to glass once there is something under it. */
function useBar() {
  const bar = useRef<HTMLElement>(null);
  useEffect(() => {
    const on = () => bar.current?.classList.toggle('is-over', window.scrollY > window.innerHeight * 0.6);
    on(); window.addEventListener('scroll', on, { passive: true });
    return () => window.removeEventListener('scroll', on);
  }, []);
  return bar;
}

export default function Landing() {
  const root = useGlass(), bar = useBar();
  return (
    <div className="lab" ref={root}>
      <div className="lab-sky" aria-hidden="true"><i /><i /><i /></div>
      <a href="#main" className="sr-only">Skip to content</a>
      <div className="lab-hero">
        <nav ref={bar} className="lab-nav" aria-label="Main">
          <Link href="/" className="lab-brand" aria-label="Unstructured Alpha home"><i aria-hidden="true" />Unstructured Alpha</Link>
          <div>
            <a href="#lab">Try it</a>
            <a href="#pro">What Pro does</a>
            <a href="#pricing">Pricing</a>
            <a className="lab-nav-go" href={appUrl("/desk", "nav")} onClick={() => recordAppOpen("nav")}>Open the app</a>
          </div>
        </nav>
        <main id="main">
          <HeroFall onOpen={() => undefined} />
          <Tape />
          <div id="lab">
            <CrashLab onOpen={() => recordAppOpen("hero_own")}>
              <h2>Now break yours.</h2>
              <p>Tap what you own, pick a crash, then drag the gold dial to the most you could stand to lose.</p>
            </CrashLab>
          </div>
        </main>
      </div>

      <section className="lab-sec lab-wide">
        <div className="lab-two pop">
          <h2>One limit, held through every crash.</h2>
          <p className="lab-lead">The whole account in each crash, against the most you said you could stand to lose.<span className="fv-key"> Each sheet of glass is one crash. Anything under the gold pane is too much.</span></p>
        </div>
        <FiveCrashes />
        <p className="lab-look">Wondering about one stock? <a href="/crash">See how far any of them fell</a></p>
      </section>

      <section id="pro" className="lab-sec">
        <div className="lab-two pop">
          <h2>Your crash number moves while you&rsquo;re not looking.</h2>
          <p className="lab-lead">When one stock runs, it becomes a bigger piece of the wreck, and you never bought a thing. Pro works your number out again every trading morning and emails you the day it passes your limit.</p>
        </div>
        <Drift />
      </section>

      <section id="taxes" className="lab-sec">
        <div className="lab-two pop">
          <h2>Your losers can cut your tax bill. Not just in December.</h2>
          <p className="lab-lead">Sell the loser, hold its sector&rsquo;s fund for a month, then buy it back. You stay in the market and the loss counts on your taxes. We find the losses, name the fund, and tell you the day you can go back.</p>
        </div>
        <div className="lab-glass lab-tax pop">
          <div className="lab-tax-bars" role="img" aria-label={`Net losses found per $100,000, checked weekly against once in December. ${TAX_YEARS.map(([y, a, b]) => `20${y}: $${a.toLocaleString("en-US")} against $${b.toLocaleString("en-US")}`).join("; ")}`}>
            {TAX_YEARS.map(([y, a, b]) => <div key={y}><span><i className="gold" style={{ height: `${(100 * a) / TAX_TOP}%` }} /><i style={{ height: `${(100 * b) / TAX_TOP}%` }} /></span>{y}</div>)}
          </div>
          <p className="lab-tax-key"><b><i className="gold" />Checked every week: $8,736 a year</b><b><i />Checked once, in December: $4,208</b></p>
          <p className="lab-fine">Net losses found per $100,000 in made-up 10-stock accounts at real prices, 2016 to 2026, among today&rsquo;s S&amp;P 500 members. Those accounts ended 0.5% behind simply holding, on average. Much of the saving is tax put off, not cancelled. Not tax advice.</p>
        </div>
        <p className="lab-look">Losses count for this year only if you sell by December 31. <a href={appUrl("/taxes", "taxes")} onClick={() => recordAppOpen("taxes")}>See what you could use</a></p>
      </section>

      <section className="lab-sec">
        <h2 className="pop">It checks three other things people miss.</h2>
        <div className="lab-checks">
          <div className="lab-glass tilt pop"><svg viewBox="0 0 200 80" aria-hidden="true"><path d="M0 46h70l14-6 12 8 8-2" /><path className="hot" d="M104 46v26" /><path d="M104 72l20-6 18 4 22-10 36 2" /></svg><h3>A bad earnings night</h3><p>How much one report could cost you, from that company&rsquo;s own last eight, and what to trim first.</p></div>
          <div className="lab-glass tilt pop"><svg viewBox="0 0 200 80" aria-hidden="true"><path d="M0 20l50 14 40 20 40-6 30 18 40 4" /><path className="gold" d="M0 70h200" /></svg><h3>One stock too big</h3><p>The position that quietly grew past the size you set, and how many shares bring it back.</p></div>
          <div className="lab-glass tilt pop"><svg viewBox="0 0 200 80" aria-hidden="true"><path d="M0 60l40-16 30 8 40-26 40 6 50-22" /><path className="gold" d="M0 65l40-16 30 8 40-26 40 6 50-22" /></svg><h3>The same bet twice</h3><p>Two funds that move as one. You only need one of them.</p></div>
        </div>
      </section>

      <section id="pricing" className="lab-sec">
        <h2 className="pop">Crash it for free. Pay to stay fixed.</h2>
        <div className="lab-prices">
          <div className="lab-price lab-glass tilt pop">
            <h3>Free</h3>
            <p className="lab-amt">$0</p>
            <ul>
              <li>Your whole account, up to 100 holdings, through all five crashes</li>
              <li>The first repair trade</li>
              <li>The losses you could use on your taxes, and the biggest swap</li>
              <li>The top two of the other checks</li>
              <li>Price charts with earnings days marked</li>
              <li>An image of your crash to share</li>
              <li>An exposure report: rates, inflation, oil, credit spreads and the dollar</li>
            </ul>
            <a className="lab-btn lab-btn-line" href={appUrl("/desk", "free_plan")} onClick={() => recordAppOpen("free_plan")}>Start free</a>
          </div>
          <div className="lab-price lab-price-pro lab-glass tilt pop">
            <h3>Investor Pro</h3>
            <p className="lab-amt">$20<span> a month</span></p>
            <ul>
              <li>Every repair trade, with share counts</li>
              <li>Your crash number, checked every trading morning</li>
              <li>An email the day it passes your limit</li>
              <li>Every tax loss worth taking, all year, with the day you can buy back</li>
              {BROKER_LIVE && <li>Your broker connected, and sell orders you approve</li>}
              <li>Every other check, not just the top two</li>
              <li>Up to 60 holdings in the exposure report, instead of 15</li>
              <li>Your holdings&rsquo; earnings dates in your own calendar</li>
            </ul>
            <a className="lab-btn" href={appUrl("/upgrade-to-pro", "pro_plan")} onClick={() => recordAppOpen("pro_plan")}>Try Pro free for 7 days</a>
            <p className="lab-fine">Cancel any time. Early-access price; it may change.</p>
          </div>
        </div>
      </section>

      <section id="faq" className="lab-sec">
        <h2>Fair questions</h2>
        <div className="lab-faq">
          {FAQ_ITEMS.map((f) => <details key={f.q}><summary>{f.q}</summary><p>{f.a}</p></details>)}
        </div>
      </section>

      <section className="lab-close pop">
        <h2>Find out before the next one does it for real.</h2>
        <a className="lab-btn" href={appUrl("/desk", "closing")} onClick={() => recordAppOpen("closing")}>Crash my real portfolio</a>
      </section>

      <footer className="lab-foot">
        <p className="lab-links">
          <a href={appUrl("/desk", "footer")}>Crash test</a><a href={appUrl("/taxes", "footer")}>Taxes</a>
          <a href="/crash">How far did it fall?</a><a href="/tax-loss">Tax loss calculator</a><a href="/exposure">Stock pages</a><a href="/earnings">Earnings dates</a><a href="/tools">Free tools</a>
          <a href="/learn">How to read a result</a><a href="/evidence">Does it hold up?</a>
          <a href={`${APP_URL}/methodology`}>Methodology</a><a href={`${APP_URL}/privacy-terms`}>Privacy and terms</a>
          <a href={`mailto:${SUPPORT}`}>Contact</a>
        </p>
        <p>
          Unstructured Alpha is an educational tool. Nothing here is personalized financial, investment, tax or legal advice,
          or a recommendation to buy, sell or hold any security. Replays show how today&rsquo;s holdings moved in past crashes.
          Past behaviour does not guarantee future results. This is not a forecast and not investment advice.
        </p>
        <p>© {new Date().getFullYear()} Unstructured Alpha</p>
      </footer>
    </div>
  );
}
