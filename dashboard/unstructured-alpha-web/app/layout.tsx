import type { Metadata, Viewport } from "next";
import Script from "next/script";
import "./globals.css";

// The canonical origin. The apex 308-redirects here, so a canonical, og:url or
// JSON-LD url on the apex would point search engines at a redirect.
const SITE_URL = "https://www.unstructuredalpha.com";
const OG_IMAGE = `${SITE_URL}/og-image.png`;

const DESCRIPTION =
  "Put the stocks and funds you own through 2008, 2020 and three more real crashes. Set the most you could stand to lose and get the trades that keep you inside it. Free, no account. Not a forecast.";

// The browser paints its own bar and the notch area with the page's ground, so there is no seam.
export const viewport: Viewport = { themeColor: "#05070c", colorScheme: "dark", viewportFit: "cover" };

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: {
    default: "Crash your portfolio. Then fix it. | Unstructured Alpha",
    template: "%s | Unstructured Alpha",
  },
  description: DESCRIPTION,
  keywords: [
    "portfolio crash test",
    "portfolio stress test",
    "2008 portfolio backtest",
    "earnings risk calculator",
    "portfolio exposure",
    "interest rate sensitivity",
    "inflation exposure",
    "dollar exposure",
    "oil exposure",
    "credit spread sensitivity",
    "portfolio risk report",
    "financial adviser tools",
    "RIA tools",
    "macro exposure",
  ],
  authors: [{ name: "Unstructured Alpha" }],
  creator: "Unstructured Alpha",
  publisher: "Unstructured Alpha",
  robots: { index: true, follow: true },
  alternates: { canonical: SITE_URL },
  openGraph: {
    type: "website",
    url: SITE_URL,
    siteName: "Unstructured Alpha",
    title: "Crash your portfolio. Then fix it.",
    description: DESCRIPTION,
    images: [
      {
        url: OG_IMAGE,
        width: 1200,
        height: 630,
        alt: "Crash your portfolio: glass towers of holdings shattering in the 2008 crash",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    site: "@UnstructuredAlpha",
    creator: "@UnstructuredAlpha",
    title: "Crash your portfolio. Then fix it.",
    description: DESCRIPTION,
    images: [OG_IMAGE],
  },
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" data-theme="dark" suppressHydrationWarning>
      <head>
        {/*
          Inter, loaded. The stylesheets always NAMED Inter, but nothing ever
          fetched it, so on a machine without Inter installed (most Macs) the
          landing page set in SF Pro while the app, which does load it, set in
          Inter. Same URL the app's index.html requests.
        */}
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        {/* The rule targets the pages/ router; this is the root layout, so the
            font already loads on every page. */}
        {/* eslint-disable-next-line @next/next/no-page-custom-font */}
        <link
          rel="stylesheet"
          href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&display=swap"
        />
        {/*
          Theme: a stored choice wins; otherwise dark. The landing is the
          dramatic surface (2026-11 redesign); the app, where reports are
          printed and screen-shared, keeps its own light default.
        */}
        <script
          dangerouslySetInnerHTML={{
            __html:
              '(function(){try{var s=localStorage.getItem("ua-theme");' +
              'var t=(s==="light"||s==="dark")?s:"dark";' +
              'document.documentElement.setAttribute("data-theme",t)}catch(e){}})()',
          }}
        />
        {/*
          Analytics beacon. Until this existed the marketing site recorded
          nothing at all, so visitor -> signup conversion had no denominator and
          could not be computed. Posted to /api/track, which next.config.ts
          rewrites to the SEO service so it is same-origin and shares the app's
          visitor_id derivation (one person = one visitor across both sites).

          Inline and dependency-free, matching the theme script above: no
          third-party analytics, nothing added to the bundle, and no cookie, so
          there is no consent banner to show. Identity is a salted server-side
          hash of coarse request attributes; the browser stores nothing.

          Next does client-side route transitions, which do not re-run a <head>
          script, so history methods are wrapped to catch them. Consecutive
          duplicates of the same path are dropped -- the defect just removed
          from the bounce metric came from counting one reader many times.
        */}
        <script
          dangerouslySetInnerHTML={{
            __html:
              '(function(){try{' +
              // Guard on window, not a closure variable. This script is
              // evaluated more than once (server-rendered head, then again on
              // hydration), and a per-closure guard let one page load record
              // two page views -- which would inflate traffic and, worse, make
              // a one-page visit look like an engaged two-page one.
              'if(window.__uaTrackInit)return; window.__uaTrackInit=1;' +
              // Internal traffic is flagged, never counted (?ua_internal=1 marks this browser).
              'var I=false;try{var q=location.search;if(/[?&]ua_internal=1/.test(q))localStorage.setItem("ua-internal","1");' +
              'if(/[?&]ua_internal=0/.test(q))localStorage.removeItem("ua-internal");I=localStorage.getItem("ua-internal")==="1";}catch(e){}' +
              'window.__uaInternal=I;' +
              'var names={"/":"Landing","/uranium":"Uranium","/tax-loss":"Tax loss"};' +
              'function send(){try{' +
              'var p=location.pathname.replace(/\\/+$/,"")||"/";' +
              'if(p===window.__uaLastPath)return; window.__uaLastPath=p;' +
              'var b=JSON.stringify({event:"page_view",page:names[p]||"Other",internal:I||undefined});' +
              'if(navigator.sendBeacon){' +
              'navigator.sendBeacon("/api/track",new Blob([b],{type:"application/json"}));' +
              '}else{fetch("/api/track",{method:"POST",body:b,keepalive:true,' +
              'headers:{"Content-Type":"application/json"}}).catch(function(){});}' +
              '}catch(e){}}' +
              'var ps=history.pushState,rs=history.replaceState;' +
              'history.pushState=function(){ps.apply(this,arguments);send();};' +
              'history.replaceState=function(){rs.apply(this,arguments);send();};' +
              'addEventListener("popstate",send);' +
              'if(document.readyState==="loading"){' +
              'addEventListener("DOMContentLoaded",send);}else{send();}' +
              '}catch(e){}})()',
          }}
        />
        <link rel="icon" href="/favicon.ico" sizes="any" />
        <link rel="apple-touch-icon" href="/logo.svg" />
        <meta name="theme-color" content="#fafaf8" />
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{
            __html: JSON.stringify({
              "@context": "https://schema.org",
              "@type": "WebApplication",
              "name": "Unstructured Alpha",
              "url": SITE_URL,
              "applicationCategory": "FinanceApplication",
              "operatingSystem": "Web",
              "description": DESCRIPTION,
              "offers": [
                { "@type": "Offer", "name": "Free", "price": "0", "priceCurrency": "USD", "description": "Exposure report for one portfolio, up to 15 holdings." },
                { "@type": "Offer", "name": "Investor Pro", "price": "20", "priceCurrency": "USD", "description": "Save portfolios, up to 25 holdings. Early-access pricing.", "priceSpecification": { "@type": "UnitPriceSpecification", "price": "20", "priceCurrency": "USD", "unitCode": "MON" } }
              ],
              "featureList": ["Interest rate exposure", "Inflation exposure", "U.S. dollar exposure", "Oil exposure", "Credit spread exposure", "Holdings behind each exposure", "Evidence label and 90% range on every number"],
              "publisher": { "@type": "Organization", "name": "Unstructured Alpha", "url": SITE_URL }
            })
          }}
        />
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{
            __html: JSON.stringify({
              "@context": "https://schema.org",
              "@type": "FAQPage",
              "mainEntity": [
                { "@type": "Question", "name": "Is Unstructured Alpha a forecast?", "acceptedAnswer": { "@type": "Answer", "text": "No. It describes how a portfolio has moved alongside interest rates, inflation expectations, the dollar, oil and credit spreads over the past three years, with a 90% range and an evidence label on every number. It does not predict returns." } },
                { "@type": "Question", "name": "How much does Unstructured Alpha cost?", "acceptedAnswer": { "@type": "Answer", "text": "The exposure report for one portfolio is free, with no account needed for the first report. Investor Pro is $20/month at early-access pricing." } },
                { "@type": "Question", "name": "Where does the data come from?", "acceptedAnswer": { "@type": "Answer", "text": "Economic series come from the Federal Reserve Bank of St. Louis (FRED); prices come from Yahoo Finance and include dividends. Unavailable data is left out and named, never filled in." } }
              ]
            })
          }}
        />
      </head>
      <body>
        {children}
        {/* The command palette (⌘K, Ctrl+K or "/"): one script shared with every
            server-rendered page, served by the SEO service (utils/palette.py). */}
        <Script src="/palette.js" strategy="afterInteractive" />
      </body>
    </html>
  );
}
