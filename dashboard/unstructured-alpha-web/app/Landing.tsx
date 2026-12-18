'use client';

import { useState } from 'react';
import Link from 'next/link';
import './landing.css';
import LiveMovers from './LiveMovers';
import LiveStats from './LiveStats';
import HeroXray from './HeroXray';
import type { XrayFeed } from './blend';
import DailyChallenge from './DailyChallenge';
import MarketMap from './MarketMap';
import Flow from './Flow';
import Desk from './Desk';
import WeekAhead from './WeekAhead';
import { PATHS } from './sampleData';

const APP_URL = "https://app.unstructuredalpha.com";
const PILOT_EMAIL = "support@unstructuredalpha.com";

type AppOpenAction =
  | "nav"
  | "mobile_nav"
  | "hero_sample"
  | "hero_own"
  | "report_sample"
  | "week_ahead"
  | "free_plan"
  | "pro_plan"
  | "advisor_pilot"
  | "closing"
  | "footer";

function appUrl(path: string, action: AppOpenAction, params: Record<string, string> = {}): string {
  const url = new URL(`${APP_URL}${path}`);
  for (const [k, v] of Object.entries(params)) url.searchParams.set(k, v);
  url.searchParams.set("utm_source", "marketing_landing");
  url.searchParams.set("utm_medium", "owned");
  url.searchParams.set("utm_campaign", "exposure_report");
  url.searchParams.set("utm_content", action);
  return url.toString();
}

function recordAppOpen(action: AppOpenAction) {
  const internal = (window as unknown as { __uaInternal?: boolean }).__uaInternal || undefined;
  const body = JSON.stringify({ event: "app_opened", page: "Landing", action, internal });
  try {
    if (navigator.sendBeacon) {
      navigator.sendBeacon("/api/track", new Blob([body], { type: "application/json" }));
    } else {
      void fetch("/api/track", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body,
        keepalive: true,
      });
    }
  } catch {
    // Measurement must never block the visitor from entering the product.
  }
}

// ─── Data ─────────────────────────────────────────────────────────────────────

type FactorKey = "rates" | "inflation" | "dollar" | "oil" | "credit" | "growth";
type Evidence = "Clear" | "Tentative" | "Not distinguishable from zero" | "Not enough data";

// The economic series the exposure report measures against, mirroring
// FACTORS + GROWTH_FACTOR in dashboard/utils/exposure.py. A test asserts this
// list matches the engine, so the page cannot advertise a series it doesn't use.
const DATA_SERIES: { id: string; label: string; key: FactorKey; name: string }[] = [
  { id: "DGS10", label: "10-year Treasury yield", key: "rates", name: "Interest rates" },
  { id: "T10YIE", label: "10-year inflation expectations", key: "inflation", name: "Inflation expectations" },
  { id: "DTWEXBGS", label: "Trade-weighted U.S. dollar", key: "dollar", name: "U.S. dollar" },
  { id: "DCOILWTICO", label: "WTI crude oil price", key: "oil", name: "Oil and energy" },
  { id: "BAA10Y", label: "Baa corporate bond spread", key: "credit", name: "Credit spreads" },
  { id: "INDPRO", label: "Industrial production (monthly)", key: "growth", name: "Economic growth" },
];

// A real report: the app's "balanced" sample, computed by the same engine on
// data through 2026-11-13 (156 weeks from 2023-11-24), copied from the stored
// report rather than typed in. Kept as a dated example, not a live number, so
// the page never shows something stale as current; the date is on screen.
// `holders`: each holding's share of that exposure (report "contributions"),
// the ones adding to it; a holding pushing the other way is left out.
const SAMPLE = {
  name: "Balanced ETF portfolio",
  holdings: [["VTI", 40], ["BND", 30], ["VXUS", 20], ["GLD", 5], ["TIP", 5]] as [string, number][],
  asOf: "Nov 13, 2026",
  window: "156 weeks, Nov 2023 to Nov 2026",
  rows: [
    { key: "dollar" as FactorKey, label: "U.S. dollar", shock: "the dollar rose 2%", unit: "dollar +2%", impact: -0.71, low: -0.83, high: -0.58, evidence: "Clear" as Evidence,
      holders: [["VXUS", 78], ["GLD", 23], ["BND", 1]] as [string, number][] },
    { key: "rates" as FactorKey, label: "Interest rates", shock: "the 10-year yield rose 0.25 points", unit: "yield +0.25 pt", impact: -0.62, low: -0.70, high: -0.54, evidence: "Clear" as Evidence,
      holders: [["BND", 74], ["TIP", 12], ["VTI", 12], ["GLD", 3]] as [string, number][] },
    { key: "inflation" as FactorKey, label: "Inflation expectations", shock: "inflation expectations rose 0.25 points", unit: "breakeven +0.25 pt", impact: 0.32, low: 0.08, high: 0.56, evidence: "Tentative" as Evidence,
      holders: [["VTI", 41], ["VXUS", 33], ["TIP", 23], ["BND", 13]] as [string, number][] },
    { key: "credit" as FactorKey, label: "Credit spreads", shock: "credit spreads widened 0.25 points", unit: "Baa spread +0.25 pt", impact: -0.17, low: -0.37, high: 0.04, evidence: "Not distinguishable from zero" as Evidence,
      holders: [] as [string, number][] },
    { key: "oil" as FactorKey, label: "Oil and energy", shock: "oil rose 10%", unit: "oil +10%", impact: -0.10, low: -0.17, high: -0.03, evidence: "Tentative" as Evidence,
      holders: [["VXUS", 97], ["VTI", 18]] as [string, number][] },
  ],
};

const EVIDENCE: { label: Evidence; body: string }[] = [
  { label: "Clear", body: "Strong enough to hold up even after allowing for testing five factors at once." },
  { label: "Tentative", body: "Suggestive, but could plausibly be noise. Worth watching, not relying on." },
  { label: "Not distinguishable from zero", body: "The measured relationship is within the range of random noise. Not the same as no exposure." },
  { label: "Not enough data", body: "Too little price history to measure reliably, so nothing is shown." },
];

const FAQ_ITEMS = [
  {
    q: "Is this a forecast?",
    a: "No. Every number describes how a portfolio has moved alongside an economic force over the past three years. Relationships change, so it is a description of exposure, not a prediction of returns. We tested whether this kind of data could predict markets and found it could not; those results are published on the research page.",
  },
  {
    q: "How is exposure calculated?",
    a: "We compare three years of weekly portfolio returns with weekly changes in interest rates, inflation expectations, the dollar, oil and credit spreads, while accounting for the overall stock market. Each result comes with a 90% range, the number of weeks used, and an evidence label. Growth is measured separately on monthly data and is always marked as limited evidence.",
  },
  {
    q: "Why account for the stock market?",
    a: "Rates, oil and the dollar often move on the same days stocks do. Without separating that out, almost every stock portfolio would look sensitive to everything. The report shows what is left after the market's own movement is removed.",
  },
  {
    q: "What does \"Not distinguishable from zero\" mean?",
    a: "It means the measured relationship is small enough that it could be random noise. We show it rather than hide it, because knowing a portfolio is not meaningfully exposed to something is useful too.",
  },
  {
    q: "Do I need an account?",
    a: "Not for your first report. A free account lets you save a portfolio and come back to it.",
  },
  {
    q: "Can advisers use this with clients?",
    a: "Investor Pro includes a one-page client summary, ready to print or save as a PDF. If you advise clients and need more than that, write to us.",
  },
  {
    q: "Is this investment advice?",
    a: "No. Unstructured Alpha is an educational and informational tool. It does not know your circumstances and does not recommend buying or selling anything.",
  },
  {
    q: "Where does the data come from?",
    a: "Economic series come from the Federal Reserve Bank of St. Louis (FRED). Prices come from Yahoo Finance and include dividends. If a series or price history is unavailable, it is left out and named in the report, never filled in.",
  },
];

// ─── Helpers ──────────────────────────────────────────────────────────────────

function pct(v: number): string {
  return `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(2)}%`;
}

function evClass(label: string): string {
  if (label === "Clear") return "lp-ev lp-ev-clear";
  if (label === "Tentative") return "lp-ev lp-ev-tent";
  if (label === "Not enough data") return "lp-ev lp-ev-nodata";
  return "lp-ev lp-ev-zero";
}

// Shorter label in the dense panel; the full wording is the title and the
// accessible name, so "uncertain" is never shown as "zero".
function evShort(label: Evidence): string {
  return label === "Not distinguishable from zero" ? "Not distinguishable" : label;
}

function EvidenceChip({ label, short = false }: { label: Evidence; short?: boolean }) {
  return (
    <span className={evClass(label)} title={label} aria-label={`Evidence: ${label}`}>
      <i aria-hidden="true" />{short ? evShort(label) : label}
    </span>
  );
}

// ─── Graphics ─────────────────────────────────────────────────────────────────

const SCALE = 1.0;   // percent at each end of the panel's axis; every row shares it

/**
 * One row's diverging bar on a shared axis: the estimate as a bar from zero,
 * the 90% range as a thin line with end caps. Direction is position plus the
 * sign printed beside it; the fill says how strong the evidence is (solid,
 * lighter, outline), so neither colour nor shape carries meaning alone.
 */
function DivergingBar({ impact, low, high, evidence }: { impact: number; low: number; high: number; evidence: Evidence }) {
  const pos = (v: number) => 50 + (Math.max(-SCALE, Math.min(SCALE, v)) / SCALE) * 50;
  const left = Math.min(pos(0), pos(impact));
  const width = Math.abs(pos(impact) - pos(0));
  const tone = evidence === "Clear" ? "is-clear" : evidence === "Tentative" ? "is-tent" : "is-zero";
  return (
    <div className="lp-dbar" aria-hidden="true">
      <span className="lp-dbar-zero" />
      <span className={`lp-dbar-fill ${tone} ${impact < 0 ? "is-neg" : "is-pos"}`} style={{ left: `${left}%`, width: `${width}%` }} />
      <span className="lp-dbar-range" style={{ left: `${pos(low)}%`, width: `${pos(high) - pos(low)}%` }} />
    </div>
  );
}

/** The sample report as the product draws it: the hero's centrepiece. */
function SamplePanel() {
  return (
    <figure className="lp-panel" aria-labelledby="lp-panel-title">
      <div className="lp-panel-top">
        <div>
          <p className="lp-panel-kicker">Sample report · data through {SAMPLE.asOf}</p>
          <h2 id="lp-panel-title" className="lp-panel-title">{SAMPLE.name}</h2>
        </div>
        <ul className="lp-panel-holdings" aria-label="Holdings and weights">
          {SAMPLE.holdings.map(([t, w]) => <li key={t}><b>{t}</b>{w}%</li>)}
        </ul>
      </div>
      <p className="lp-panel-take">
        Clearly sensitive to the <b>U.S. dollar</b> and <b>interest rates</b>. VXUS carries most of the dollar
        exposure; BND most of the rate exposure.
      </p>
      <div className="lp-ptable" role="table" aria-label="Exposure to each economic force">
        <div className="lp-prow lp-prow-head" role="row">
          <span role="columnheader">Force</span>
          <span role="columnheader" className="lp-paxis"><span>−1%</span><span>0</span><span>+1%</span></span>
          <span role="columnheader" className="lp-num">Estimate</span>
          <span role="columnheader">Evidence</span>
        </div>
        {SAMPLE.rows.map((r) => (
          <div key={r.key} className="lp-prow" role="row">
            <span role="cell" className="lp-pforce">
              <i className={`lp-fdot f-${r.key}`} aria-hidden="true" />
              <span><b>{r.label}</b><small title={`In weeks when ${r.shock}`}>per {r.unit}</small></span>
            </span>
            <span role="cell" className="lp-pbar"><DivergingBar {...r} /></span>
            <span role="cell" className="lp-num lp-pest"><b>{pct(r.impact)}</b><small>{pct(r.low)} to {pct(r.high)}</small></span>
            <span role="cell"><EvidenceChip label={r.evidence} short /></span>
          </div>
        ))}
      </div>
      <figcaption className="lp-panel-foot">
        Typical same-week move beyond the stock market when each force moved by the stated amount, with its 90%
        range. {SAMPLE.window}. The past, not a forecast.
      </figcaption>
    </figure>
  );
}

/** One small illustration per step: holdings, the measurement, the report. Shapes, not figures. */
function StepArt({ n }: { n: 1 | 2 | 3 }) {
  if (n === 1) {
    return (
      <svg className="lp-art" viewBox="0 0 240 120" aria-hidden="true">
        {[["VTI", 40], ["BND", 30], ["VXUS", 20], ["GLD", 5], ["TIP", 5]].map(([t, w], i) => (
          <g key={t as string} transform={`translate(${16 + (i % 3) * 72} ${20 + Math.floor(i / 3) * 46})`}>
            <rect width="64" height="34" rx="8" className="lp-art-chip" />
            <text x="10" y="21" className="lp-art-t">{t}</text>
            <text x="56" y="21" textAnchor="end" className="lp-art-s">{w}%</text>
          </g>
        ))}
        <g transform="translate(160 66)"><rect width="64" height="34" rx="8" className="lp-art-chip lp-art-add" />
          <text x="32" y="22" textAnchor="middle" className="lp-art-s">+ add</text></g>
      </svg>
    );
  }
  if (n === 2) {
    // A cloud of weekly points and the fitted slope with its band: what "measured" means.
    const pts = Array.from({ length: 46 }, (_, i) => {
      const x = 14 + ((i * 37) % 212), noise = Math.sin(i * 12.9898) * 43758.5453;
      const y = 92 - (x - 14) * 0.28 + ((noise - Math.floor(noise)) - 0.5) * 46;
      return [x, y];
    });
    return (
      <svg className="lp-art" viewBox="0 0 240 120" aria-hidden="true">
        <path d="M14,86 L226,30 L226,52 L14,104 Z" className="lp-art-band" />
        {pts.map(([x, y], i) => <circle key={i} cx={x} cy={y} r="2.4" className="lp-art-pt" />)}
        <line x1="14" y1="95" x2="226" y2="41" className="lp-art-fit" />
        <line x1="14" y1="112" x2="226" y2="112" className="lp-art-axis" />
      </svg>
    );
  }
  return (
    <svg className="lp-art" viewBox="0 0 240 120" aria-hidden="true">
      <line x1="120" y1="10" x2="120" y2="112" className="lp-art-axis" />
      {[[-78, 1], [-66, 1], [34, 0.5], [-16, 0], [-10, 0.5]].map(([w, s], i) => (
        <g key={i}>
          <rect x={w < 0 ? 120 + w : 120} y={16 + i * 20} width={Math.abs(w)} height="9" rx="2"
                className={s === 1 ? "lp-art-bar" : s === 0.5 ? "lp-art-bar lp-art-soft" : "lp-art-bar lp-art-ring"} />
        </g>
      ))}
    </svg>
  );
}

/** What the three evidence labels look like on one axis. An illustration, labelled so. */
function EvidenceArt() {
  const rows: [string, number, number, number, string][] = [
    ["Clear", 0.62, 0.48, 0.76, "is-clear"],
    ["Tentative", 0.3, 0.06, 0.54, "is-tent"],
    ["Not distinguishable from zero", -0.12, -0.36, 0.12, "is-zero"],
  ];
  const X = (v: number) => 196 + ((v + 1) / 2) * 190;
  return (
    <figure className="lp-evart">
      <svg viewBox="0 0 400 176" role="img" aria-label="Illustration: a Clear reading sits well away from zero, a Tentative one has a range that only just excludes zero, and a reading not distinguishable from zero has a range that crosses it.">
        <line x1={X(0)} y1="8" x2={X(0)} y2="152" className="lp-evart-zero" />
        <text x={X(0)} y="170" textAnchor="middle" className="lp-evart-lab">0</text>
        {rows.map(([label, v, lo, hi, tone], i) => {
          const y = 30 + i * 48;
          return (
            <g key={label}>
              <text x="8" y={y + 4} className="lp-evart-name">{label === "Not distinguishable from zero" ? "Not distinguishable" : label}</text>
              <line x1={X(lo)} y1={y} x2={X(hi)} y2={y} className="lp-evart-range" />
              <line x1={X(lo)} y1={y - 6} x2={X(lo)} y2={y + 6} className="lp-evart-range" />
              <line x1={X(hi)} y1={y - 6} x2={X(hi)} y2={y + 6} className="lp-evart-range" />
              <rect x={Math.min(X(0), X(v))} y={y - 5} width={Math.abs(X(v) - X(0))} height="10" rx="2" className={`lp-evart-bar ${tone}`} />
            </g>
          );
        })}
      </svg>
      <figcaption className="lp-small">Illustration: the bar is the estimate, the line its 90% range.</figcaption>
    </figure>
  );
}

const SPARK_META: Record<string, { fmt: (v: number) => string; change: (a: number, b: number) => string }> = {
  rates: { fmt: (v) => `${v.toFixed(2)}%`, change: (a, b) => `${b - a >= 0 ? "+" : "−"}${Math.abs(b - a).toFixed(2)} pts` },
  inflation: { fmt: (v) => `${v.toFixed(2)}%`, change: (a, b) => `${b - a >= 0 ? "+" : "−"}${Math.abs(b - a).toFixed(2)} pts` },
  dollar: { fmt: (v) => v.toFixed(1), change: (a, b) => `${b >= a ? "+" : "−"}${Math.abs((b / a - 1) * 100).toFixed(1)}%` },
  oil: { fmt: (v) => `$${v.toFixed(2)}`, change: (a, b) => `${b >= a ? "+" : "−"}${Math.abs((b / a - 1) * 100).toFixed(1)}%` },
  credit: { fmt: (v) => `${v.toFixed(2)}%`, change: (a, b) => `${b - a >= 0 ? "+" : "−"}${Math.abs(b - a).toFixed(2)} pts` },
};

/** The published series itself, three years, as a small area chart. */
function Spark({ k }: { k: string }) {
  const p = PATHS[k];
  if (!p || p.values.length < 3) return null;
  const v = p.values, lo = Math.min(...v), hi = Math.max(...v), W = 200, H = 56;
  const pts = v.map((y, i) => [(i / (v.length - 1)) * W, H - 4 - ((y - lo) / (hi - lo || 1)) * (H - 8)]);
  const line = pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  return (
    <svg className={`lp-spark f-${k}`} viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true">
      <defs><linearGradient id={`lp-sg-${k}`} x1="0" x2="0" y1="0" y2="1">
        <stop offset="0" stopColor="var(--fc)" stopOpacity="0.35" /><stop offset="1" stopColor="var(--fc)" stopOpacity="0" />
      </linearGradient></defs>
      <path d={`${line} L${W},${H} L0,${H} Z`} fill={`url(#lp-sg-${k})`} />
      <path d={line} fill="none" stroke="var(--fc)" strokeWidth="1.6" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

/** A small picture of each free tool, so the library is browsed by eye. Shapes, not figures. */
function ToolThumb({ href }: { href: string }) {
  const bars = (vals: number[]) => vals.map((v, i) => (
    <rect key={i} x={v < 0 ? 60 + v : 60} y={8 + i * 11} width={Math.abs(v)} height="6" rx="1.5" className="lp-th-bar" />
  ));
  switch (href) {
    case "/xray": return <svg className="lp-th" viewBox="0 0 120 64" aria-hidden="true"><line x1="60" y1="4" x2="60" y2="60" className="lp-th-axis" />{bars([-34, 22, -10, 6, 16])}</svg>;
    case "/exposure": return <svg className="lp-th" viewBox="0 0 120 64" aria-hidden="true">{[0, 1, 2, 3, 4].map((i) => <g key={i}><rect x="8" y={8 + i * 11} width="22" height="6" rx="1.5" className="lp-th-soft" /><rect x="36" y={8 + i * 11} width={[60, 44, 70, 30, 52][i]} height="6" rx="1.5" className="lp-th-bar" /></g>)}</svg>;
    case "/etfs": return <svg className="lp-th" viewBox="0 0 120 64" aria-hidden="true"><circle cx="60" cy="32" r="22" className="lp-th-ring" /><path d="M60,10 A22,22 0 0 1 81,38 L60,32 Z" className="lp-th-fill" /><path d="M60,32 L81,38 A22,22 0 0 1 48,51 Z" className="lp-th-soft" /></svg>;
    case "/sectors": return <svg className="lp-th" viewBox="0 0 120 64" aria-hidden="true">{Array.from({ length: 15 }, (_, i) => <rect key={i} x={10 + (i % 5) * 21} y={6 + Math.floor(i / 5) * 18} width="19" height="16" rx="2" className="lp-th-cell" opacity={[0.9, 0.3, 0.6, 0.15, 0.75, 0.4, 0.85, 0.2, 0.55, 0.35, 0.25, 0.7, 0.45, 0.95, 0.3][i]} />)}</svg>;
    case "/map": return <svg className="lp-th" viewBox="0 0 120 64" aria-hidden="true"><line x1="60" y1="4" x2="60" y2="60" className="lp-th-axis" /><line x1="8" y1="32" x2="112" y2="32" className="lp-th-axis" />{[[30, 20], [44, 28], [70, 14], [84, 40], [52, 46], [92, 22], [36, 40], [76, 50], [24, 30], [66, 36]].map(([x, y], i) => <circle key={i} cx={x} cy={y} r="3" className="lp-th-fill" opacity={i % 3 ? 0.9 : 0.45} />)}</svg>;
    case "/scenario": return <svg className="lp-th" viewBox="0 0 120 64" aria-hidden="true">{[0, 1, 2].map((i) => <g key={i}><line x1="14" y1={14 + i * 18} x2="106" y2={14 + i * 18} className="lp-th-axis" /><circle cx={[70, 42, 88][i]} cy={14 + i * 18} r="5" className="lp-th-knob" /></g>)}</svg>;
    case "/compare": return <svg className="lp-th" viewBox="0 0 120 64" aria-hidden="true"><line x1="60" y1="4" x2="60" y2="60" className="lp-th-axis" />{[0, 1, 2, 3].map((i) => <g key={i}><rect x={[30, 46, 60, 60][i]} y={8 + i * 13} width={[30, 14, 22, 8][i]} height="4" rx="1" className="lp-th-bar" /><rect x={[38, 60, 60, 52][i]} y={13 + i * 13} width={[22, 18, 34, 8][i]} height="4" rx="1" className="lp-th-soft" /></g>)}</svg>;
    default: return <svg className="lp-th" viewBox="0 0 120 64" aria-hidden="true">{[[6, 6, 50, 26], [60, 6, 54, 16], [60, 26, 26, 32], [90, 26, 24, 32], [6, 36, 50, 22]].map(([x, y, w, h], i) => <rect key={i} x={x} y={y} width={w} height={h} rx="2" className="lp-th-cell" opacity={[0.85, 0.35, 0.6, 0.2, 0.5][i]} />)}</svg>;
  }
}

function Mini({ kind }: { kind: "report" | "scenario" | "drivers" | "evidence" }) {
  if (kind === "report") {
    return (
      <div className="lp-mini lp-mini-report" aria-hidden="true">
        {SAMPLE.rows.slice(0, 3).map((r) => (
          <div key={r.key}><i className={`lp-fdot f-${r.key}`} /><DivergingBar {...r} /><b className="lp-num">{pct(r.impact)}</b></div>
        ))}
      </div>
    );
  }
  if (kind === "scenario") {
    return (
      <div className="lp-mini lp-mini-scenario" aria-hidden="true">
        {["Market", "Interest rates", "U.S. dollar"].map((l, i) => (
          <div key={l}><span>{l}</span><span className="lp-mini-track"><i style={{ left: `${[62, 70, 38][i]}%` }} /></span></div>
        ))}
      </div>
    );
  }
  if (kind === "drivers") {
    // Shape only: a waterfall's anatomy, with no figures, so it cannot be read as a result.
    return (
      <svg className="lp-mini lp-mini-drivers" viewBox="0 0 200 72" aria-hidden="true">
        <line x1="0" y1="40" x2="200" y2="40" className="lp-mini-axis" />
        {[[8, 14, 26], [44, 14, 10], [80, 24, 8], [116, 32, 10], [152, 14, 26]].map(([x, y, h], i) => (
          <rect key={i} x={x} y={y} width="30" height={h} rx="3" className={i === 4 ? "lp-mini-total" : "lp-mini-step"} />
        ))}
      </svg>
    );
  }
  return (
    <div className="lp-mini lp-mini-ev" aria-hidden="true">
      <EvidenceChip label="Clear" /><EvidenceChip label="Tentative" /><EvidenceChip label="Not distinguishable from zero" short />
    </div>
  );
}

// ─── Page ─────────────────────────────────────────────────────────────────────

// The public tools, mirroring utils/tools_page.py (same hrefs and icons).
const FREE_TOOLS: { href: string; title: string; blurb: string; icon: React.ReactNode }[] = [
  { href: "/xray", title: "Portfolio X-ray", blurb: "Click the stocks and funds you own. See in seconds how the mix moves with the economy, and what drives it.",
    icon: <><rect x="4" y="4" width="16" height="16" rx="3" /><path d="M8 15l3-4 2 2 3-5" /></> },
  { href: "/exposure", title: "Stocks", blurb: "Every stock against rates, inflation, the dollar, oil and credit. Filter by sector or by what held up.",
    icon: <path d="M4 6h16M4 12h16M4 18h10" /> },
  { href: "/etfs", title: "ETFs", blurb: "Bond, sector, dividend and commodity funds: how each moved with rates, inflation, the dollar, oil and credit.",
    icon: <><circle cx="12" cy="12" r="8" /><path d="M12 4v8l6 4" /></> },
  { href: "/sectors", title: "Sector heatmap", blurb: "How each sector moved with each force. Click a cell for the stocks behind it.",
    icon: <><rect x="4" y="4" width="7" height="7" rx="1" /><rect x="13" y="4" width="7" height="7" rx="1" /><rect x="4" y="13" width="7" height="7" rx="1" /><rect x="13" y="13" width="7" height="7" rx="1" /></> },
  { href: "/map", title: "Stock map", blurb: "Every stock on any two forces at once. Light up a sector, find a ticker.",
    icon: <><circle cx="8" cy="15" r="2" /><circle cx="15" cy="8" r="2" /><circle cx="17" cy="16" r="2" /><path d="M4 4v16h16" /></> },
  { href: "/scenario", title: "Build a scenario", blurb: "Move all five forces at once, or pick one like an inflation scare.",
    icon: <><path d="M5 6h14M5 12h14M5 18h14" /><circle cx="9" cy="6" r="2" /><circle cx="15" cy="12" r="2" /><circle cx="11" cy="18" r="2" /></> },
  { href: "/compare", title: "Compare two stocks", blurb: "Two stocks on one scale, and where they clearly differ.",
    icon: <><path d="M8 4v16M16 4v16" /><circle cx="8" cy="9" r="2" /><circle cx="16" cy="15" r="2" /></> },
  { href: "/heatmap", title: "Market heatmap", blurb: "Every stock as a tile, coloured by how it moved with oil, rates or any force.",
    icon: <><rect x="3" y="4" width="10" height="7" rx="1" /><rect x="15" y="4" width="6" height="7" rx="1" /><rect x="3" y="13" width="6" height="7" rx="1" /><rect x="11" y="13" width="10" height="7" rx="1" /></> },
];


const EXPLORE_TABS = [
  ["map", "Stock map"], ["movers", "Who moved"], ["tools", "Free tools"], ["quiz", "Daily quiz"],
] as const;

function Explore() {
  const [tab, setTab] = useState<(typeof EXPLORE_TABS)[number][0]>("map");
  return (
    <section className="lp-section lp-tone lp-explore" aria-labelledby="explore-title">
      <div className="lp-wrap">
        <div className="lp-explore-head">
          <div>
            <p className="lp-kicker">Free, no account</p>
            <h2 id="explore-title" className="lp-h2">Explore the whole market, measured.</h2>
          </div>
          <div className="lp-explore-tabs" role="tablist" aria-label="Explore">
            {EXPLORE_TABS.map(([k, label]) => (
              <button key={k} type="button" role="tab" id={`lp-ex-${k}`} aria-controls={`lp-exp-${k}`}
                      aria-selected={tab === k} onClick={() => setTab(k)}>{label}</button>
            ))}
          </div>
        </div>
        <div role="tabpanel" id="lp-exp-map" aria-labelledby="lp-ex-map" hidden={tab !== "map"}>
          <p className="lp-body lp-narrow">
            Each dot is a stock or fund, placed by how it has moved with two economic forces. Energy rises
            with oil; homebuilders and REITs fall when rates rise. Pick the forces, light up a sector, hover to
            read a name, click to open it.
          </p>
          <MarketMap />
          <a className="lp-textlink" href="/map">Open the full stock map <span aria-hidden="true">→</span></a>
        </div>
        <div role="tabpanel" id="lp-exp-movers" aria-labelledby="lp-ex-movers" hidden={tab !== "movers"}>
          <LiveMovers />
        </div>
        <div role="tabpanel" id="lp-exp-tools" aria-labelledby="lp-ex-tools" hidden={tab !== "tools"}>
          <p className="lp-body lp-narrow">
            S&amp;P 500 companies and popular funds, measured weekly with the same engine. Look one up, try a
            move, or test what you think you know &mdash; then measure your own portfolio the same way.
          </p>
          <ul className="lp-library">
            {FREE_TOOLS.map((t) => (
              <li key={t.href}>
                <a href={t.href}>
                  <ToolThumb href={t.href} />
                  <span className="lp-lib-title">
                    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth={1.6}
                         strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{t.icon}</svg>
                    <b>{t.title}</b>
                  </span>
                  <span>{t.blurb}</span>
                </a>
              </li>
            ))}
          </ul>
          <a className="lp-textlink" href="/tools">All free tools →</a>
        </div>
        <div role="tabpanel" id="lp-exp-quiz" aria-labelledby="lp-ex-quiz" hidden={tab !== "quiz"}>
          <DailyChallenge />
        </div>
      </div>
    </section>
  );
}

// How the categories of portfolio tool differ. Described by what each answers, not by brand,
// and with no competitor prices: listings disagree, and a wrong number would be ours.
const COMPARE: { name: string; question: string; points: string[]; who: string; ours?: boolean }[] = [
  { name: "Holdings X-ray tools", question: "What do I own?",
    points: ["Asset mix, sectors and regions", "Fees and fund overlap", "No link to rates, oil or the dollar"],
    who: "Self-directed investors" },
  { name: "Academic factor tools", question: "How do I load on value, size and momentum?",
    points: ["Style factors from academic data sets", "You read the regression yourself", "Little on economic forces"],
    who: "Quant-minded investors" },
  { name: "Advisor stress-test suites", question: "What if a recession hits?",
    points: ["Scenario libraries for client meetings", "Priced for firms, often per seat", "Scenario shocks chosen in advance"],
    who: "Advisory firms" },
  { name: "Unstructured Alpha", question: "Which forces move this portfolio, through which holdings, and how sure is it?",
    points: ["Rates, inflation, the dollar, oil and credit, from your holdings' own prices",
             "Every number with a 90% range and an evidence label",
             "A published out-of-sample record, failures included"],
    who: "Self-directed investors, free to start", ours: true },
];

export default function Landing({ xray }: { xray: XrayFeed | null }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const toggleTheme = () => {
    const current = document.documentElement.dataset.theme === "light" ? "light" : "dark";
    const next = current === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    window.localStorage.setItem("ua-theme", next);
  };

  const sampleUrl = (action: AppOpenAction) => appUrl("/", action, { sample: "balanced" });

  return (
    <div className="lp">
      <a href="#main" className="sr-only">Skip to content</a>

      {/* ── Hero: the one dark, dramatic surface ─────────────────────────── */}
      <div className="lp-hero-band">
        <div className="lp-hero-stars"><MarketMap backdrop /></div>
        <nav className="lp-nav" aria-label="Main">
          <div className="lp-wrap lp-nav-inner">
            <Link href="/" className="lp-brand" aria-label="Unstructured Alpha home">
              UNSTRUCTURED <span>ALPHA</span>
            </Link>
            <div className="lp-nav-links">
              <a href="#how-it-works">How it works</a>
              <a href="/tools">Free tools</a>
              <a href={`${APP_URL}/methodology`}>Methodology</a>
              <a href={`${APP_URL}/research`}>Research</a>
              <a href="#pricing">Pricing</a>
              {/* The app's own toggle: it names the theme you would switch TO.
                  Both labels render and CSS shows the right one, so the server
                  HTML and the stored theme can never disagree at hydration. */}
              <button type="button" className="lp-search" data-ua-palette aria-label="Search stocks, forces and tools">
                <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6" /><path d="M20 20l-4-4" /></svg>
                Search<kbd>/</kbd>
              </button>
              <button type="button" className="lp-theme" onClick={toggleTheme}
                      aria-label="Switch between light and dark theme">
                <span className="lp-theme-to-dark"><span aria-hidden="true">&#9789;</span>DARK</span>
                <span className="lp-theme-to-light"><span aria-hidden="true">&#9788;</span>LIGHT</span>
              </button>
              <a href={sampleUrl("nav")} onClick={() => recordAppOpen("nav")}
                 className="lp-btn lp-btn-primary lp-btn-sm">Try a sample report</a>
            </div>
            <button type="button" className="lp-search lp-search-m" data-ua-palette aria-label="Search stocks, forces and tools">
              <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6" /><path d="M20 20l-4-4" /></svg>
            </button>
            <button type="button" className="lp-menu-btn" aria-expanded={mobileOpen}
                    aria-controls="lp-mobile" onClick={() => setMobileOpen(!mobileOpen)}>
              <span aria-hidden="true" className="lp-menu-icon" />Menu
            </button>
          </div>
          <div id="lp-mobile" className={`lp-mobile${mobileOpen ? " open" : ""}`}>
            <a href="#how-it-works" onClick={() => setMobileOpen(false)}>How it works</a>
            <a href="/tools">Free tools</a>
            <a href={`${APP_URL}/methodology`}>Methodology</a>
            <a href={`${APP_URL}/research`}>Research</a>
            <a href="#pricing" onClick={() => setMobileOpen(false)}>Pricing</a>
            <a href="#faq" onClick={() => setMobileOpen(false)}>FAQ</a>
            <button type="button" onClick={toggleTheme}>Switch light / dark theme</button>
            <a href={sampleUrl("mobile_nav")} onClick={() => recordAppOpen("mobile_nav")}>Try a sample report</a>
          </div>
        </nav>

        <header className="lp-wrap lp-hero">
          <div className="lp-hero-copy">
            <p className="lp-kicker">Portfolio exposure · measured weekly</p>
            <h1 className="lp-h1">See the <span className="lp-grad">forces</span> inside your portfolio.</h1>
            <p className="lp-lead">
              Measure how your holdings have moved with rates, inflation, the dollar, oil and credit&mdash;with
              the uncertainty shown.
            </p>
            <div className="lp-cta-row">
              <a href={sampleUrl("hero_sample")} onClick={() => recordAppOpen("hero_sample")}
                 className="lp-btn lp-btn-primary">Try a sample portfolio</a>
              <a href={appUrl("/", "hero_own")} onClick={() => recordAppOpen("hero_own")}
                 className="lp-textlink">Use my own holdings <span aria-hidden="true">→</span></a>
            </div>
            <form className="lp-lookup" action="/go" method="get" role="search">
              <label htmlFor="lp-lookup-t">Or look up one stock</label>
              <div className="lp-lookup-row">
                <input id="lp-lookup-t" name="t" placeholder="AAPL" autoComplete="off"
                       spellCheck={false} maxLength={15} />
                <button type="submit" aria-label="See its exposure"><span aria-hidden="true">→</span></button>
              </div>
            </form>
            <p className="lp-hero-facts">Free · No account for your first report · Not a forecast, not investment advice</p>
          </div>
          <div className="lp-hero-art">
            {/* The live X-ray IS the first screen (2026-12-09): real readings rendered on the server
                (page.tsx, refreshed hourly), so they are in the first HTML. The static sample is
                only the fallback if the feed cannot be read. */}
            <HeroXray initial={xray} fallback={<SamplePanel />} />
          </div>
        </header>
        <LiveStats />
      </div>

      <main id="main">
        <Desk />
        {/* ── Inside the sample: who carries each exposure ───────────────── */}
        <section className="lp-section" aria-labelledby="sample-title">
          <div className="lp-wrap lp-split">
            <div>
              <p className="lp-kicker">Inside the report</p>
              <h2 id="sample-title" className="lp-h2">Every exposure, traced to the holdings behind it.</h2>
              <p className="lp-body">
                In the sample, BND carries 74% of the measured rate exposure and VXUS 78% of the dollar
                exposure. The report shows this for every force, with the evidence for each holding, so you can
                see what to look at before you change anything.
              </p>
              <a href={sampleUrl("report_sample")} onClick={() => recordAppOpen("report_sample")}
                 className="lp-btn lp-btn-secondary">Open the full sample report</a>
            </div>
            <Flow holdings={SAMPLE.holdings}
                  forces={SAMPLE.rows.filter((r) => r.holders.length).map((r) => ({ key: r.key, label: r.label, impact: r.impact, evidence: r.evidence }))} />
          </div>
        </section>

        {/* ── The week ahead, live: the recurring feature ────────────────── */}
        <WeekAhead href={appUrl("/", "week_ahead")} onOpen={() => recordAppOpen("week_ahead")} />

        {/* ── How it works ──────────────────────────────────────────────── */}
        <section id="how-it-works" className="lp-section">
          <div className="lp-wrap">
            <p className="lp-kicker">How it works</p>
            <h2 className="lp-h2">From holdings to a plain-English report in about a minute.</h2>
            <ol className="lp-steps">
              <li>
                <StepArt n={1} />
                <span className="lp-step-n">01</span>
                <h3 className="lp-h3">Enter holdings</h3>
                <p className="lp-body">Paste tickers with weights, upload a CSV, or start from a sample. Stocks and ETFs both work.</p>
              </li>
              <li>
                <StepArt n={2} />
                <span className="lp-step-n">02</span>
                <h3 className="lp-h3">We measure</h3>
                <p className="lp-body">Three years of weekly returns are compared with weekly changes in five core economic series from the Federal Reserve, and 14 more forces measured beyond them, with the stock market accounted for.</p>
              </li>
              <li>
                <StepArt n={3} />
                <span className="lp-step-n">03</span>
                <h3 className="lp-h3">You read it plainly</h3>
                <p className="lp-body">Each exposure shows its size, a 90% range, the weeks of data used, the holdings behind it, and how strong the evidence is.</p>
              </li>
            </ol>
            <h3 className="lp-h3 lp-caps-title">One measurement, four ways to use it</h3>
            <div className="lp-caps">
              <a className="lp-cap" href={`${APP_URL}/`}>
                <Mini kind="report" />
                <h3 className="lp-h3">Exposure report</h3>
                <p className="lp-body">What a portfolio has moved with, force by force, with a range, an evidence label and the holdings behind each one.</p>
                <span className="lp-textlink">Open the report →</span>
              </a>
              <a className="lp-cap" href={`${APP_URL}/scenarios`}>
                <Mini kind="scenario" />
                <h3 className="lp-h3">Scenario lab</h3>
                <p className="lp-body">Move the stock market and any of 19 forces, and see the estimated move with its range, what each force contributed, and which holdings carry it.</p>
                <span className="lp-textlink">Run a stress test →</span>
              </a>
              <a className="lp-cap" href={`${APP_URL}/`}>
                <Mini kind="drivers" />
                <h3 className="lp-h3">What drove returns</h3>
                <p className="lp-body">The last 4 to 52 weeks broken into the market, each force, and what none of them explains, adding up to the total.</p>
                <span className="lp-textlink">See it in the report →</span>
              </a>
              <a className="lp-cap" href="/evidence">
                <Mini kind="evidence" />
                <h3 className="lp-h3">Does it hold up?</h3>
                <p className="lp-body">How readings measured this way held up over the following year, out of sample, across the S&amp;P 500 — published whatever it shows.</p>
                <span className="lp-textlink">Read the track record →</span>
              </a>
            </div>
          </div>
        </section>

        {/* ── Explore: the map, who moved, the free tools and the daily quiz, one at a time ──
            (2026-12-09) Four sections, ~3,800px on desktop and ~6,000px on a phone, became one
            tabbed block. Every panel stays in the HTML (hidden, not removed) for crawlers. */}
        <Explore />

        {/* ── Evidence and method ──────────────────────────────────────── */}
        <section className="lp-section" aria-labelledby="evidence-title">
          <div className="lp-wrap lp-split lp-split-even">
            <div>
              <p className="lp-kicker">Every number is labelled</p>
              <h2 id="evidence-title" className="lp-h2">We tell you how much to trust each result.</h2>
              <p className="lp-body">
                Statistics can make noise look meaningful. Each exposure carries one of four labels, and the bar
                for &ldquo;Clear&rdquo; is raised because five factors are tested at once.
              </p>
              <a className="lp-textlink" href="/learn">How to read a result, with a playground →</a>
            </div>
            <div>
            <EvidenceArt />
            <dl className="lp-evlist">
              {EVIDENCE.map((e) => (
                <div key={e.label}>
                  <dt><EvidenceChip label={e.label} /></dt>
                  <dd>{e.body}</dd>
                </div>
              ))}
            </dl>
            </div>
          </div>
          <div className="lp-wrap lp-split lp-split-even lp-not">
            <div>
              <p className="lp-kicker">What this is not</p>
              <h3 className="lp-h3 lp-h3-lg">Not a forecast. Not a stock pick.</h3>
              <p className="lp-body">
                We spent months testing whether macro data could predict markets. It could not do so
                reliably, and we publish those failed tests rather than hide them. So this product measures
                what a portfolio is exposed to today and says nothing about what happens next.
              </p>
              <p className="lp-links">
                <a className="lp-textlink" href={`${APP_URL}/research`}>Read the research record →</a>
                <a className="lp-textlink" href={`${APP_URL}/methodology`}>Read the methodology →</a>
              </p>
            </div>
            <div>
              <p className="lp-kicker">Who it is for</p>
              <h3 className="lp-h3 lp-h3-lg">Investors who want to see inside the mix.</h3>
              <p className="lp-body">
                <strong>Self-directed investors:</strong> check whether a portfolio that looks diversified
                is quietly concentrated in one economic force.
              </p>
              <p className="lp-body">
                <strong>Anyone explaining a portfolio:</strong> show, on one page, why it moves when rates
                or oil move and which holdings cause it.
              </p>
            </div>
          </div>
        </section>

        {/* ── Data: a reference layout, not six cards ─────────────────────── */}
        <section className="lp-section lp-tone" aria-labelledby="data-title">
          <div className="lp-wrap lp-split lp-split-even">
            <div>
              <p className="lp-kicker">Data</p>
              <h2 id="data-title" className="lp-h2">19 economic forces, from public sources</h2>
              <p className="lp-body">
                Prices from Yahoo Finance, adjusted for dividends. Economic series from the Federal Reserve Bank
                of St. Louis (FRED); the charts are the series themselves over the sample&rsquo;s three years, to {SAMPLE.asOf}. The five core forces and economic growth are listed here; 14 more are measured
                beyond the core five: short-term rates, market volatility, mortgage rates, gold, copper, natural
                gas, bitcoin, small vs large companies, value vs growth, momentum, the euro, the yen, emerging
                markets and China.
              </p>
            </div>
            <ul className="lp-sparks" aria-label="Core economic series">
              {DATA_SERIES.map((d) => {
                const p = PATHS[d.key], m = SPARK_META[d.key];
                return (
                  <li key={d.id} className={`f-${d.key}`}>
                    <div className="lp-spark-head">
                      <span><i className={`lp-fdot f-${d.key}`} aria-hidden="true" /><b>{d.name}</b></span>
                      <code>{d.id}</code>
                    </div>
                    <div className="lp-small">{d.label}</div>
                    {p && m ? (<>
                      <Spark k={d.key} />
                      <div className="lp-spark-foot">
                        <b className="lp-num">{m.fmt(p.values[p.values.length - 1])}</b>
                        <span>{m.change(p.values[0], p.values[p.values.length - 1])} over three years</span>
                      </div>
                    </>) : <div className="lp-spark-none">Monthly series, measured separately and always marked as limited evidence.</div>}
                  </li>
                );
              })}
            </ul>
          </div>
        </section>

        {/* ── Pricing ───────────────────────────────────────────────────── */}
        {/* ── How it compares: by category, honestly (docs/MARKET_SWOT.md, 2026-12-09) ── */}
        <section className="lp-section lp-tone" aria-labelledby="cmp-title">
          <div className="lp-wrap">
            <p className="lp-kicker">How it compares</p>
            <h2 id="cmp-title" className="lp-h2">Built for a question the usual tools don&rsquo;t ask.</h2>
            <p className="lp-body lp-narrow">
              Most portfolio tools answer what you own, or how you load on academic style factors. Firms pay
              for scenario suites. None of these is built to trace your holdings to the economic forces that
              move them, with a confidence label on every number.
            </p>
            <div className="lp-cmp" role="table" aria-label="How portfolio tools compare">
              {COMPARE.map((c) => (
                <div key={c.name} className={`lp-cmp-col${c.ours ? " lp-cmp-ours" : ""}`} role="row">
                  <div className="lp-cmp-name" role="rowheader">{c.name}</div>
                  <div className="lp-cmp-q" role="cell">&ldquo;{c.question}&rdquo;</div>
                  <ul role="cell">{c.points.map((p) => <li key={p}>{p}</li>)}</ul>
                  <div className="lp-cmp-who" role="cell">{c.who}</div>
                </div>
              ))}
            </div>
            <p className="lp-small lp-cmp-note">
              Categories, not products: compare any tool you use against the question it answers.
            </p>
          </div>
        </section>

        <section id="pricing" className="lp-section">
          <div className="lp-wrap">
            <p className="lp-kicker">Pricing</p>
            <h2 className="lp-h2">Early-access pricing</h2>
            <p className="lp-body lp-narrow">These prices are being tested with early users and may change.</p>
            <div className="lp-prices">
              <div className="lp-price">
                <div className="lp-price-name">Free</div>
                <div className="lp-price-amount">$0</div>
                <div className="lp-small">No card, no account for your first report</div>
                <a href={appUrl("/", "free_plan")} onClick={() => recordAppOpen("free_plan")}
                   className="lp-btn lp-btn-secondary">Start free</a>
                <ul>
                  <li>Exposure report for one portfolio, up to 15 holdings</li>
                  <li>Holdings behind each exposure</li>
                  <li>The week ahead: earnings and releases that have moved your holdings, next 7 days</li>
                  <li>Range and evidence label on every number</li>
                  <li>Save one portfolio with a free account</li>
                  <li>A weekly email when its exposures change</li>
                  <li>Public methodology and research record</li>
                </ul>
              </div>
              <div className="lp-price lp-price-feature">
                <div className="lp-price-name">Investor Pro</div>
                <div className="lp-price-amount">$20<span className="lp-small"> / month</span></div>
                <div className="lp-small">Cancel anytime</div>
                <a href={appUrl("/pricing", "pro_plan")} onClick={() => recordAppOpen("pro_plan")}
                   className="lp-btn lp-btn-primary">See Investor Pro</a>
                <ul>
                  <li>The weeks ahead: four weeks of earnings and releases, in your Sunday email</li>
                  <li>An email when a holding&rsquo;s earnings date is confirmed</li>
                  <li>Your holdings&rsquo; earnings dates in your own calendar</li>
                  <li>Measure up to 60 holdings per portfolio, instead of 15</li>
                  <li>Save up to 3 portfolios and switch between them</li>
                  <li>A one-page client summary, ready to print or save as a PDF</li>
                  <li>Download the report&rsquo;s numbers as a CSV</li>
                  <li>Alerts when an exposure crosses a line you set</li>
                  <li>Everything in Free</li>
                </ul>
              </div>
            </div>
            {/* The Advisor tier is faded (2026-12-09) until there are paying Pro users and a fuller
                product: no price or pitch here, one line for anyone who asks. */}
            <p className="lp-small lp-price-advisers">
              Advising clients? <a className="lp-textlink" href={`mailto:${PILOT_EMAIL}?subject=Advisers`}>Write to us</a>.
            </p>
          </div>
        </section>

        {/* ── FAQ ───────────────────────────────────────────────────────── */}
        <section id="faq" className="lp-section lp-tone">
          <div className="lp-wrap lp-split lp-split-faq">
            <div>
              <p className="lp-kicker">FAQ</p>
              <h2 className="lp-h2">Questions</h2>
            </div>
            <div className="lp-faq">
              {FAQ_ITEMS.map((item) => (
                <details key={item.q}>
                  <summary>{item.q}</summary>
                  <p>{item.a}</p>
                </details>
              ))}
            </div>
          </div>
        </section>

        {/* ── Closing ───────────────────────────────────────────────────── */}
        <section className="lp-closing">
          <div className="lp-closing-stars"><MarketMap backdrop /></div>
          <div className="lp-wrap lp-closing-inner">
            <h2 className="lp-h2">See what a portfolio is exposed to.</h2>
            <p className="lp-body">Start with a sample, or paste your own holdings. It takes about a minute.</p>
            <div className="lp-cta-row">
              <a href={sampleUrl("closing")} onClick={() => recordAppOpen("closing")}
                 className="lp-btn lp-btn-primary">Try a sample portfolio</a>
            </div>
          </div>
        </section>
      </main>

      <footer className="lp-footer">
        <div className="lp-wrap">
          <div className="lp-footer-brand">UNSTRUCTURED <span>ALPHA</span></div>
          <div className="lp-footer-links">
            <a href={appUrl("/", "footer")} onClick={() => recordAppOpen("footer")}>Exposure report</a>
            <a href={`${APP_URL}/methodology`}>Methodology</a>
            <a href={`${APP_URL}/research`}>Research</a>
            <a href="#pricing">Pricing</a>
            <a href="#faq">FAQ</a>
            <a href={`${APP_URL}/privacy-terms`}>Privacy &amp; Terms</a>
          </div>
          <p>
            Unstructured Alpha is an educational and informational tool. Nothing on this site is personalized
            financial, investment, tax or legal advice, or a recommendation to buy, sell or hold any security.
            Exposure figures describe how portfolios have moved in the past; relationships change and past
            behaviour does not guarantee future results.
          </p>
          <p>© {new Date().getFullYear()} Unstructured Alpha</p>
        </div>
      </footer>
    </div>
  );
}
