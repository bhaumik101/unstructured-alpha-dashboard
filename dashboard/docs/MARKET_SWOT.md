# Market research and internal SWOT

Internal, 2026-12-09. What the market offers, where this product stands, and the
gaps worth taking. Sources at the end; competitor prices come from third-party
listings that disagree with each other, so the landing page quotes none of them.

## The market, by the question each tool answers

| Category | Question | Examples | Price signal | Economic forces? |
|---|---|---|---|---|
| Holdings X-ray | What do I own? | Morningstar Investor X-Ray, Koyfin holdings matrix | Morningstar Investor ~$249/yr; Koyfin from ~$39/mo (listings) | No |
| Academic factor tools | How do I load on value, size, momentum? | Portfolio Visualizer factor regression | Free tier; paid ~$360+/yr (listings) | Style factors, not macro |
| Advisor risk and stress suites | What if a recession hits? | HiddenLevers (Orion), Orion Risk Intelligence, Nitrogen, YCharts | HiddenLevers listed from ~$300/mo to $2,400/mo; others quote only | Scenario shocks, firm-priced |
| Research terminals | Everything, for a professional | Koyfin, YCharts | $39+/mo to enterprise | Charts, not measured exposures |
| **Unstructured Alpha** | Which forces move this portfolio, through which holdings, how sure? | — | Free; Pro $20/mo ($16 annual); Advisor pilot $149/mo | **Yes, measured, labelled, out-of-sample record** |

A search for a retail tool that measures a portfolio's exposure to rates, inflation,
the dollar, oil and credit found research commentary and one patent, not a product.

## SWOT

### Strengths
* **A real empty niche:** measured macro exposure for one portfolio, traced to holdings,
  with a range and evidence label on every number. Advisor suites that touch it are priced
  in the hundreds per month per firm.
* **Evidence nobody else publishes:** a walk-forward record (Clear readings held up 72% of the
  time the next year, over three test years), failures included; the catalyst research that
  withdrew its own headline when earnings were found inside it.
* **Breadth already built:** 941 stocks and funds measured weekly, 19 forces, public
  pages per stock, sector heatmap, stock map, scenarios, compare, catalysts (earnings ranked
  across 837 stocks), alerts, weekly emails.
* **Cheap to run, now stable:** 10 Render services after the 2026-12-09 clean-up; the weekly
  job finishes inside 512MB.

### Weaknesses
* **The app is Streamlit:** ~4s to interactive, ~107 requests and ~680KB on first load; a
  10-step tour covered the screen on a first visit; the builder sat below the fold (moved up
  2026-12-09).
* **The landing is long:** 12 sections, ~12,000px on desktop and ~20,000px on a phone.
* **Positioning was implicit:** nothing on the landing said how this differs from tools a
  visitor already knows (added 2026-12-09).
* **Abstract value:** "exposure to credit spreads" needs translating into a decision a
  person recognises.
* **Thin proof of demand:** few paying users; the Advisor tier is hand-sold.
* **No future earnings dates:** the one validated catalyst has no published next date.

### Opportunities
1. **Advisors priced out of stress-test suites.** A one-page client exhibit ("why your
   portfolio moves when rates move, and which holdings cause it") at a fraction of suite
   pricing. Lead the Advisor pitch with the PDF export and a white-label summary.
2. **Rate-cut and oil-shock news cycles.** Each Fed meeting or oil spike is a reason to check
   exposure: the free X-ray and per-stock pages are the share-ready hooks; time content to the
   catalyst calendar (FOMC, CPI, jobs) now that it has official dates.
3. **SEO surface already exists:** ~1,000 public pages (one per stock, sector, force). Add
   comparison and "what moves X" content around them.
4. **Earnings reactions as a free hook:** "how much has this stock moved on its own earnings,
   against 837 others" is unique, validated and easy to understand.
5. **Speed as a differentiator:** move the first screen (sample report, X-ray) onto the fast
   Next.js/edge pages, and hand off to the app only for a saved portfolio.

### Threats
* **Terminals add a macro tab:** Koyfin or Morningstar could add rate and oil sensitivity.
  Defence: the evidence labels and published record, which are slow to copy honestly.
* **AI chat tools** that "explain your portfolio" without measuring anything; confident and
  free. Defence: show the range and the evidence label; say what is not known.
* **Regulatory tone:** anything read as advice. Keep "it is not a forecast" everywhere.
* **Data providers:** Yahoo Finance throttling and changes (seen 2026-12-09); ALFRED timeouts
  from Render. FRED's API with a key is now the calendar's source.

## Gaps acted on (2026-12-09)
* Landing: a "How it compares" section by category (no brands or prices), and the
  out-of-sample record in the proof strip under the hero, read from the live feed.
* Landing: section padding 104 -> 84px desktop, 72 -> 56px phone.
* App: the builder above the forces row on the first screen; the tour one step shorter.
* Next-step 1 done: the landing's first screen is the live X-ray, server-rendered with the
  starter mixes' readings (ISR, hourly), so real numbers are in the first HTML (22KB gzipped;
  hero readable at ~0.4s on a phone, ~0.8s desktop, local build); the duplicate "Try it now"
  section is gone.

## Next, in order of expected effect
1. Make the landing's first screen the product: a live sample report and X-ray that run
   at the edge in under a second, instead of a handoff to the 4-second app.
2. Advisor kit: client-ready PDF exhibit, white-label header, a pricing page that names the
   price of a stress-test seat as the comparison (once a verifiable figure is in hand).
3. Translate each exposure into a decision ("if rates rise 0.25 pt, this portfolio has
   typically moved about $X per $10,000") on the landing's sample card.
4. A shorter landing: fold the map, the click-a-mix and the free-tools sections into one
   interactive block.
5. Earnings-reaction pages per stock as a free SEO hook.

## Sources
* Macrosynergy, wealth management with macro factors: https://macrosynergy.com/research/wealth-management-with-macro-factors/
* Koyfin pricing guide: https://www.koyfin.com/pricing-llm-info/ ; TraderHQ, Koyfin vs Morningstar Investor: https://traderhq.com/koyfin-vs-morningstar-investor/
* Portfolio Visualizer listings: https://nexusfi.com/d/platforms/portfolio-visualizer ; https://portfoliometrics.net/portfolio-visualizer-comparison
* HiddenLevers pricing (Capterra): https://www.capterra.com/p/179454/HiddenLevers/pricing/ ; Orion Risk Intelligence: https://orion.com/advisor-tech/risk-intelligence
* Fintech landing patterns: https://designrevision.com/blog/fintech-saas-landing-pages.md ; https://www.saasframe.io/blog/10-saas-landing-page-trends-for-2026-with-real-examples
