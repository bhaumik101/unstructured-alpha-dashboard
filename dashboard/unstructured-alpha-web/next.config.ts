import type { NextConfig } from "next";

/**
 * The SEO service (a FastAPI app on Render) generates 329 crawlable pages:
 * /ticker/{SYMBOL}, /signal/{id}, /signals/report, plus a sitemap and robots.
 * They were reachable only at seo.unstructuredalpha.com, while this site — the
 * brand domain — returned 404 for every one of those paths and served no
 * robots.txt or sitemap at all. Requesting /sitemap.xml here returned the Next
 * HTML shell, which Google rejects as a sitemap outright.
 *
 * The effect was that ranking signals accumulated on a subdomain nobody links
 * to, separately from the domain that carries the brand, and crawlers arriving
 * at the apex were given no map of the site.
 *
 * These rewrites proxy those paths to the SEO service. Rewrites, not redirects,
 * deliberately: a redirect would send both users and crawlers to the subdomain
 * and preserve the split. A rewrite keeps the URL on www and serves the
 * upstream response, so the pages are genuinely part of this domain.
 *
 * Paired with SEO_BASE_URL=https://www.unstructuredalpha.com on the Render
 * service (see dashboard/render.yaml). Both halves are required — proxying the
 * pages while their canonical tags still point at seo.* would tell search
 * engines the subdomain is the real home and waste the consolidation.
 *
 * Note the ordering constraint: Next matches its own routes first, so if a page
 * is ever added at app/ticker/... it will shadow the proxy for that path.
 */

const SEO_ORIGIN =
  process.env.SEO_ORIGIN ?? "https://seo.unstructuredalpha.com";

const nextConfig: NextConfig = {
  async rewrites() {
    return [
      { source: "/ticker/:symbol", destination: `${SEO_ORIGIN}/ticker/:symbol` },
      // The current product's crawlable pages: one per measured stock.
      { source: "/exposure", destination: `${SEO_ORIGIN}/exposure` },
      { source: "/exposure/:symbol", destination: `${SEO_ORIGIN}/exposure/:symbol` },
      { source: "/proven", destination: `${SEO_ORIGIN}/proven` },
      { source: "/catalysts", destination: `${SEO_ORIGIN}/catalysts` },
      // Each stock's next earnings date and how much it moves on earnings.
      { source: "/earnings", destination: `${SEO_ORIGIN}/earnings` },
      { source: "/earnings/:symbol", destination: `${SEO_ORIGIN}/earnings/:symbol` },
      // Investor Pro's private calendar feed (a secret token per account). Not in the sitemap.
      { source: "/calendar/:name", destination: `${SEO_ORIGIN}/calendar/:name` },
      { source: "/evidence", destination: `${SEO_ORIGIN}/evidence` },
      { source: "/explore", destination: `${SEO_ORIGIN}/explore` },
      { source: "/map", destination: `${SEO_ORIGIN}/map` },
      { source: "/heatmap", destination: `${SEO_ORIGIN}/heatmap` },
      { source: "/mylist", destination: `${SEO_ORIGIN}/mylist` },
      { source: "/scenario", destination: `${SEO_ORIGIN}/scenario` },
      { source: "/compare", destination: `${SEO_ORIGIN}/compare` },
      { source: "/quiz", destination: `${SEO_ORIGIN}/quiz` },
      { source: "/quiz/og.png", destination: `${SEO_ORIGIN}/quiz/og.png` },
      { source: "/guess", destination: `${SEO_ORIGIN}/guess` },
      { source: "/guess/og.png", destination: `${SEO_ORIGIN}/guess/og.png` },
      { source: "/changes", destination: `${SEO_ORIGIN}/changes` },
      { source: "/tools", destination: `${SEO_ORIGIN}/tools` },
      { source: "/learn", destination: `${SEO_ORIGIN}/learn` },
      { source: "/exposure.csv", destination: `${SEO_ORIGIN}/exposure.csv` },
      // The landing page's live demo reads this; same-origin, so no CORS.
      { source: "/landing.json", destination: `${SEO_ORIGIN}/landing.json` },
      { source: "/go", destination: `${SEO_ORIGIN}/go` },
      { source: "/sectors", destination: `${SEO_ORIGIN}/sectors` },
      { source: "/etfs", destination: `${SEO_ORIGIN}/etfs` },
      { source: "/xray", destination: `${SEO_ORIGIN}/xray` },
      { source: "/xray.json", destination: `${SEO_ORIGIN}/xray.json` },
      { source: "/palette.js", destination: `${SEO_ORIGIN}/palette.js` },
      { source: "/xray/og.png", destination: `${SEO_ORIGIN}/xray/og.png` },
      { source: "/sectors/:name", destination: `${SEO_ORIGIN}/sectors/:name` },
      { source: "/embed/:symbol", destination: `${SEO_ORIGIN}/embed/:symbol` },
      { source: "/og/:name", destination: `${SEO_ORIGIN}/og/:name` },
      { source: "/forces", destination: `${SEO_ORIGIN}/forces` },
      { source: "/when", destination: `${SEO_ORIGIN}/when` },
      { source: "/crash", destination: `${SEO_ORIGIN}/crash` },
      { source: "/crash/:name", destination: `${SEO_ORIGIN}/crash/:name` },
      { source: "/when/:slug", destination: `${SEO_ORIGIN}/when/:slug` },
      { source: "/forces/:key", destination: `${SEO_ORIGIN}/forces/:key` },
      { source: "/signal/:id", destination: `${SEO_ORIGIN}/signal/:id` },
      { source: "/signals/report", destination: `${SEO_ORIGIN}/signals/report` },
      // The weekly brief. Added to the SEO service and to its sitemap, but not
      // here -- so /brief served 200 on seo.* and 404 on www, while the sitemap
      // advertised the www URL to Google and the subscriber email's "Read in
      // browser" link pointed at it. Anything the SEO service serves AND lists
      // in its sitemap has to be proxied here too; tests/test_www_proxies_seo_routes.py
      // now checks that rather than trusting this list to stay complete.
      { source: "/brief", destination: `${SEO_ORIGIN}/brief` },
      { source: "/brief/:id", destination: `${SEO_ORIGIN}/brief/:id` },
      { source: "/sitemap.xml", destination: `${SEO_ORIGIN}/sitemap.xml` },
      { source: "/robots.txt", destination: `${SEO_ORIGIN}/robots.txt` },
      // The weekly public email (seo/subscribe_api.py): sign-up, double opt-in
      // confirmation, one-click unsubscribe. Replaces an unused Next route that
      // logged addresses to stdout when its Resend audience was not configured.
      { source: "/api/subscribe", destination: `${SEO_ORIGIN}/api/subscribe` },
      { source: "/subscribe/confirm", destination: `${SEO_ORIGIN}/subscribe/confirm` },
      { source: "/unsubscribe", destination: `${SEO_ORIGIN}/unsubscribe` },
      // The free earnings-date email on each /earnings page (utils/earnings_watch.py).
      { source: "/api/watch", destination: `${SEO_ORIGIN}/api/watch` },
      { source: "/watch/confirm", destination: `${SEO_ORIGIN}/watch/confirm` },
      { source: "/watch/stop", destination: `${SEO_ORIGIN}/watch/stop` },
      // Authenticated Pro API traffic is transparently proxied to the existing
      // FastAPI service. Authorization headers pass through the rewrite; the
      // public Next.js deployment never stores or validates raw API keys.
      { source: "/api/v1/:path*", destination: `${SEO_ORIGIN}/api/v1/:path*` },
      // NOTE: /api/track is deliberately NOT rewritten. It is a real route at
      // app/api/track/route.ts, because the visitor's IP has to be forwarded
      // explicitly. A plain rewrite would present this server's address to the
      // upstream, every landing visitor would hash to the same visitor_id, and
      // the dashboard would confidently report one unique visitor forever.
    ];
  },
};

export default nextConfig;
