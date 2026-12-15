# Growth map

A living map of how Unstructured Alpha grows: the funnel, the measured numbers at
each step, the current bottleneck, what has shipped against it, and what is next.
Update the numbers when you ship; every figure here is measured, with its source.
Supersedes the July `ROADMAP.md` / `SWOT_AND_ROADMAP.md` / `DISTRIBUTION_PLAYBOOK.md`,
which describe the retired signals product.

**Goal:** retail investors (and advisers) use the free tools to see how their stocks
and portfolios move with economic forces, come back weekly, and some pay for
Investor Pro (alerts, weekly tracking). Uncertainty always shown; never a forecast
or advice.

**North-star metric:** weekly *tool users* — people who did something on a public
tool (`tool_used`, added in #360), not just loaded a page.

## The funnel

```
 discovery          arrive               use                 report               keep                  pay
 search / social -> www public pages  -> a tool (X-ray,   -> app report       -> account: saved      -> Investor Pro
 / links            (landing, 545       quiz, what-if...)    (free, no           portfolio, weekly      (alerts,
                    stock pages, ...)                        account)            email, streak          $20/mo)
```

## Numbers (last full week, Nov 9–15 2026)

| Step | Measure | Value | Source |
|---|---|---|---|
| Arrive | marketing-site visitors | 51 last week, 40 in the first 3 days of this week — **overcounted, see below** | `analytics_events` page_view site=marketing, scripted bursts excluded |
| Return | returning visitors (seen in an earlier week) | app: 8 of 125 came back on another day (6%) over two months; site: **not measurable before #366** | `growth_metrics` `returning` |
| Arrive | public-tool page views | **36** (2–8 before) | same, page ≠ Landing |
| Use | tool users | *not measured until #360* | `tool_used` |
| Report | landing → app clicks | 2 in 14 days (~4% of landing visitors) | `app_opened` |
| Report | reports generated | 3 in 14 days | `exposure_report_generated` |
| App | "app visitors" | 61 — **inflated**: 30 were one-page crawler-like sessions on Nov 13 | page_view, site≠marketing |
| Keep | accounts | 7 total, last signup Jul 23; no signup attempt since | `users`, `signup_started` |
| Keep | weekly-email opt-ins | 0 | `users.exposure_email_opted_in` |
| Pay | Pro | 2 (likely internal) | billing |

**Visitor ids on the marketing site were broken until #366.** The beacon relay goes
www → SEO service, and Render's Cloudflare front stamps `cf-connecting-ip` with the
Vercel server that relayed it; the visitor id hashed that changing server address,
not the person. Evidence: of 279 marketing visitor ids since Sep 20, none spanned
more than 11.7 minutes (90% were a single event), while app ids span up to 32 days.
So site visitor counts before Nov 19 are inflated by an unknown factor, and returning
site visitors were invisible. The trend (more traffic in November) still holds, since
the error was the same every week. From #366 the id is the visitor's.
Separately, the SEO service and the app hash with different keys (the SEO service has
no `ANALYTICS_HASH_SALT`), so one person is two ids across site and app — which is
why "crossed" has always been 0. That needs the owner action below.

Indexing (Nov 19): stock and sector pages appear in a public web-search index with
their data; one result was on the origin host (seo.unstructuredalpha.com), whose pages
carry a www canonical -- engines consolidate on www. IndexNow accepted all 600 URLs.
Confirm coverage in Search Console once verified.

Product health (Nov 19): 545 stocks + 46 ETFs measured, data through Nov 13; all 593
sitemap URLs and 640 internal links return 200; 22 key pages clean at 390px and
1280px (no JS errors, no overflow, one h1). Neon usage ~0.74 CU-h/day (~51 of ~100/month).

## The bottleneck, in order

1. **Discovery.** ~50 people a week. Nothing downstream matters until this grows.
   Google Search Console is not yet verified, so there is no search data at all.
2. **Activation.** ~4% of landing visitors click into the app. Whether the live
   hero X-ray engages people was unmeasured until #360.
3. **Retention.** The learning streak is browser-only; the weekly public email is
   built (#363) and waits on one env var to switch on.
4. **Monetisation.** Pro alerts shipped (#357). The weekly job sends from our own
   verified domain (brief@unstructuredalpha.com) -- no setup needed (#362).

## Shipped (newest first)

| PR | What | Moves |
|---|---|---|
| #373 | **"What moved when"**: 28 pages answering "which stocks went up when rates fell / oil rose / …" with measured evidence (research-driven bet, see `docs/RESEARCH_2026-11.md`). Also fixes every natural-gas reading (spot-price spikes) and adds a guard that excludes any spike-dominated force — *verified Nov 25: re-measured from UNG, EQT +0.11% → +1.89% per 10% gas move (Clear); gas /when pages indexable and submitted to IndexNow* | discovery, activation, trust |
| #374 | **Internal traffic flag + calmer pages.** `?ua_internal=1` marks the owner's browsers; their visits and our checks never count. Stock and When pages show the answer first and fold the detail into labelled panels with a one-line preview (XOM: 5,308 → 2,640 px), all still in the HTML for search | measurement, activation, retention |
| #375 | **Visual redesign, landing + report.** Dark editorial hero with a real dated report panel and a starfield of the 545 real stocks; market map (any two forces, live); holdings→forces flow; force sparklines. Report leads with the answer: workspace header, summary tiles, takeaway, aligned exposure table, flow diagram; skeleton loading; brand tokens across the app | activation, retention, trust |
| #376 | **Public pages in the new brand**, and "Where XOM sits among 545 stocks" on every stock page: a server-drawn map of every stock on its two largest readings, sector lit, the stock ringed | activation, discovery |
| #380 | **Answers on arrival** for Compare and X-ray: a bare page shows a worked example instead of an empty form; the last X-ray mix is remembered; the owner's phone excluded from visitor counts | activation |
| #381 | **Coming back.** "Your desk" on the landing for a returning visitor (level, streak, path with the next step, recent stocks, today's games) and a ⌘K / `/` command palette on every page (stocks, forces, tools, questions) | retention, navigation |
| #382 | **Desk v2: growing on the platform.** 12-week practice heatmap with longest run; eight practice-only milestones with progress rings and a one-time "New"; "N changes since you looked" in the stocks you viewed, same rule as My list. Landing logic now has its own `npm test` in CI | retention, learning |
| #383 | **Glass command bar in the app.** Nav and account controls become one frosted object: blueprint grid, teal→gold light rail with a one-time glint, glass chips of one height; a bell with a corner count badge and a ring-avatar account chip, docked inside the bar wherever it fits (≥1320px, 680–1000px) | trust, retention |
| #384 | **A calmer first page, edge to edge.** The report's first page leads with one glass "Measure a portfolio" card (samples as a quiet way in), the four numbers as one slim strip, and the stored record in tabs below; the app now spans the full desktop width instead of stopping at 1200px | activation |
| #385 | **First-visit walkthrough + dashboard row.** A newcomer's first front-page visit gets a 10-step glass spotlight tour; two steps are click-it steps (measure the Balanced sample, open Change holdings) that block everything but the highlighted button; ends with three places to explore. "What the forces did" becomes a dashboard row above the builder; "Take the one-minute tour" relaunches it | activation |
| #387 | **Full names beside every ticker.** The report spells out each holding ("BND · Vanguard Total Bond Market ETF") in the takeaway, main-holding column, flow diagram, per-force table, holdings grid and editor; names from local sources only, an unknown ticker shown alone | activation, trust |
| #388 | **Names for any listed stock + data-source research.** A bundled SEC ticker snapshot (10,399 companies) as the last local name source; `docs/DATA_SOURCES_2026-11.md` ranks ten free sources (N-PORT fund look-through first, weekly Henry Hub for the gas spikes, fund names from the SEC series/class data set) | activation, trust |
| #389 | **What your funds hold (SEC N-PORT look-through).** For 71 funds, each fund's latest public N-PORT becomes a card: holdings count and date, asset mix bar, bond issuers, currencies and countries, largest holdings, and a plain "why it carries this exposure here" line (VXUS: priced in other currencies → dollar; BND: bonds → rates). Funds that file no N-PORT (GLD, SPY) are named as such | activation, trust |
| #390 | **Look-through refreshes itself; the gas swap measured and rejected.** A weekly job (Tuesdays, in the universe group) checks every fund's N-PORT feed and re-parses only new filings into the database; the report prefers the newer filing. Weekly-average gas spot was measured against the live UNG futures series and rejected (largest weekly jump +301% vs +35%) | trust |
| #391 | **Names for mutual funds and share classes.** 28,845 fund names from the SEC's Investment Company Series and Class data set ("Dodge & Cox Stock Fund (Class I)", "Vanguard Total World Stock Index Fund (Admiral Shares)"), so a 401(k) portfolio reads in full; all-caps filings tidied | activation |
| #392 | **Inflation cross-check + a denser glass report.** Every report checks its inflation reading against the Cleveland Fed's model of inflation expectations (60 monthly fits; verdict pill + aligned evidence-strength bars), and says when the reading depends on the time scale. Report density: tighter section rhythm, headings with a light rail, all cards in one glass treatment, actions in one glass bar | trust |
| #393 | **Interest rates, split (NY Fed term premium).** Every report splits its interest-rate reading into the expected path of Fed policy and the term premium (NY Fed ACM model), shown beside the inflation cross-check in an equal-height glass pair; refreshed weekly | trust |
| #394 | **Checked against the Fama-French factors.** Every report re-measures its market beta against the academic Mkt-RF factor (Kenneth French's library) and fits size (SMB) and value (HML) tilts, compared with its own fund-spread readings, in a three-cell glass strip. First results: Balanced beta 0.58 vs SPY / 0.57 vs Fama-French (agrees); Growth SMB −0.27, HML −0.80, both Clear; Small value +0.76 / +0.61, both Clear. Weekly snapshot bundled, refreshed by `cron/refresh_famafrench.py` | trust |
| #395 | **The economy this quarter (Atlanta Fed GDPNow), as context.** "What changed" now shows the Atlanta Fed's latest estimate of this quarter's real GDP growth, how it moved with each update (read from ALFRED vintages, so the update date is proven, not guessed), and its record: each past quarter's final estimate beside BEA's figure. First reading: Q4 2026 +3.2%, updated Nov 18; off by 1.3 points on average over 8 quarters, widest Q4 2025 (+4.2% vs +0.2%). Labelled theirs, feeds no reading | trust |
| #397 | **Readable for a first-time investor: tap-to-define glossary and a dollar view.** Words a newcomer stops at (credit spreads, 90% range, Clear, beta, term premium, SMB/HML, ETF…) are dotted-underlined; hover or tap opens a plain definition, linking to the SEC's Investor.gov where it has a page (9 confirmed pages; our own one-liners elsewhere). A "See it in dollars" box turns every estimate into "≈ −$56 on $10,000", instantly in the browser, and a "Words used in this report" card lists them all. Also: Render build filters, so docs, tests and landing changes stop rebuilding all 18 services, and the 8 retired crons no longer rebuild at all | activation, trust, cost |
| #398 | **Proof that a reading matters, and the answer in plain English.** Every report opens with "In plain English": if you had $X in this mix, what the market and the clearest force did to it in a typical week, in dollars, and whether that held up on weeks the estimate never saw. A new "Did it show up in real weeks?" panel shows each reading's 8 biggest weeks as bars and an out-of-sample test. Study across 14 portfolios: rate readings matched 90% of big new weeks, dollar 78%, oil 66%, inflation 50% (a coin flip), so inflation readings now carry a caution when they fail | activation, trust |
| #399 | **Inflation readings must prove themselves.** An inflation reading keeps "Clear" only if it held up on weeks the estimate never saw (≥ 70% of big new weeks); otherwise it shows as Tentative, marked "was Clear" with the score. Engine-level, so reports, stock pages, the CSV and the when pages agree; stated on Methodology. Banks, high yield and small value lost Clear; TIPS kept it | trust |
| #400 | **More Clears that last, a confirmed tier, and a track record to market.** Walk-forward study (35 funds × 3 held-out years): Clear readings held 74% of next-year big weeks vs 55% for weaker ones; loosening the bar mostly adds coin flips. Shipped Holm's step-down (same 5% guarantee, ~8% more Clears) and a "5-yr confirmed" badge (75% vs 65%; 17 of 21 Clears on the study portfolios). The 74% / 55% record is now stated in reports and on Methodology | trust, marketing |
| #401 | **Single stocks get the same proof.** Walk-forward on 70 stocks × 3 held-out years: Clear readings held 71% (74% when 5-yr confirmed) vs 51-56% for weaker ones. Stock pages now open with "If you had $10,000 in XOM…" in dollars with each reading's held-up verdict, plus the proof panel, dollar view and glossary; summaries also name the clearest style/extra force (labelled untested) | activation, trust, SEO |
| #402 | **Twice the stocks, and the style forces tested.** The weekly job adds the S&P MidCap 400 (+399 companies, ~945 stock pages). Walk-forward test of the 14 extra forces: value 82%, emerging 78%, copper 72%, size 71% held up; China, natural gas, mortgage, momentum and bitcoin were coin flips and now must pass their own new-weeks test to stay Clear. Summaries state each extra force's record **Measured 2026-12-01:** 941 stocks stored (index 498/503, midcaps 396/399, funds 46/46), data through Nov 27, all written by 03:32 UTC. | SEO, trust |
| #403 | **One theme on every page, and the evidence drawn.** Audit of every route: the six pages still on the pre-redesign look (Track Record, Model Validation, Data Trust, My Profile, Privacy & Terms, sign-in) now carry the glass bar, hero band, chip section menus and teal buttons. "Does it hold up?" always shows the walk-forward results as charts (each label's held-up rate for funds and stocks against a coin-flip line; every force ranked). The stock search page opens with what the library's stocks moved with (live: 86% have a Clear link; 123 fell when rates rose, 3 rose) | trust, activation |
| #404 | **Proven findings.** A new public page, /proven, and a "Proven only" switch on the /exposure table. A finding is proven when it is a Clear reading of a force whose Clear stock readings held up at least 70% of the time on unseen weeks over 150+ big weeks: interest rates (78%), oil (78%), value vs growth (80%). Live data: 371 of 545 stocks have one (185 on the table's rates and oil columns); 123 fell when rates rose, 3 rose | discovery, trust |
| #405 | **Share cards that carry the evidence.** /proven shares a card of its headline ("371 of 545 stocks have a link that held up on weeks the test never saw") with each proven force's record; app links share the walk-forward card ("Clear readings held up 74%… weaker 55%"); stock cards mark proven findings with a PROVEN badge (XOM: oil) | discovery |
| #406 | **Track record and Model validation rewritten for the exposure product.** /track-record: three held-out test years, each label's held-up rate beside a coin-flip line (Clear 72% overall, 68-77% in every year; weaker readings 52%), Clear readings by force with inflation shown red at 48%, and what was changed because of it. /model-validation: seven checks (Holm bar, 90% ranges, market held fixed, 5-yr confirmation, unseen-weeks rule, Cleveland Fed cross-check, excluded-never-invented), settings read from the engine. The "47 signals" pages move to /signal-track-record and /signal-model-validation, marked retired | trust |
| #407 | **One set of walk-forward numbers everywhere.** /evidence's charts, the evidence share card, the report's track-record sentence, the extra-force verdicts and the proven list now all read (or are tested against) `utils/data/walkforward_summary.json`, the file /track-record draws. The force chart changes accordingly (interest rates 81% pooled over 904 big weeks, was 90% over 80; oil 77%, was 66%; inflation 48%); forces with under 100 big weeks are named with their sample instead of rated | trust |
| #408 | **Every page quotes the walk-forward numbers.** Methodology, the report's proof footer, the "5-yr confirmed" tooltip and /proven's description now read `record_pages.facts()` (from walkforward_summary.json) instead of typed figures from the earlier 14-portfolio study (rates 90%, dollar 78%, oil 66%, inflation 50% → 81%, 66%, 77%, 48%; confirmed 75/65 → 75/62). A test fails if the old figures reappear | trust |
| #409 | **Freshness watchdog fixed for the exposure product.** It had been failing every morning since November on score_snapshots and macro_narratives, whose writers were retired, which hid any real outage. Those are now named as skipped; a test fails if a check waits on a retired writer. New check: at least 90% of the active stock library re-measured within 16 days, since a weekly run that died part-way still writes a fresh newest row (live: 540 of 545 current). Verified against a real Postgres 16 | reliability |
| #410 | **The weekly library run sized for the midcaps.** ~950 targets (S&P 500 + MidCap 400 + funds) against 12 passes x ~75 stocks in 40 minutes (~900, and 12 passes take ~42 min): some pages would have gone two weeks stale. Now 16 passes (~1,200) in 75 minutes, set in code (env-overridable) since Blueprint changes may not sync. Measured locally: memory plateaus ~320 MB, so passes and time, not memory, were the limit. A test fails if default capacity drops below 1.2x the target count **Live 2026-12-01:** the whole library, track record included, done by 03:45 UTC, well inside the new limits. | discovery |
| #411 | **The walk-forward test on the public /evidence page.** www/evidence (indexable, linkable without an account) showed only the weekly S&P 500 study; it now leads with the walk-forward result the app shows: Clear 72% vs weaker 52%, 68-77% in each test year, by year, by label and by force, coin-flip tick on every bar, thin forces named. Shares the walk-forward card. Same summary file, so www cannot disagree with the app | discovery |
| #412 | **Public pages show the weekly run the morning it lands.** The SEO service kept its library copy 24 hours from whenever it was filled, so on 2026-12-01 /proven, /exposure and /exposure.csv served 545 stocks for hours after 941 were stored. The copy now also expires at Tuesday 05:30 UTC, after the run, with no extra database query (the 24-hour cache exists for the Neon quota) Live: /proven now reads "605 of 941 U.S. stocks have a Clear link" | discovery |
| #413 | **The most-viewed stocks no longer skip the weekly refresh.** On 2026-12-01, 149 of 941 pages (AAPL, MSFT, AMZN, GOOGL, XOM...) kept Nov 20 data: viewing a stock stores a row, so each had one from Nov 25-30, "fresh" by date though built on the week before, and the run skipped it. A row now counts as fresh only if measured after Monday 21:00 UTC, when the week's last series (the Fed's H.10 dollar) lands **Measured 2026-12-08:** every big name (AAPL, MSFT, AMZN, GOOGL, XOM, NVDA, META, JPM) on Dec 4 data; 788 of 941 stocks refreshed, but the run stopped at 03:31 with 151 (mostly midcaps) still on Nov 27 -- cause not yet known (Render log `supervisor_summary`). | discovery |
| #414 | **Visual pass on the public pages: wider, denser, glass.** Content was capped at 980px inside a 1160px header, so every table and card grid sat between wide empty margins. Content, call-to-action band and footer now share the header's width; prose keeps a 75ch measure; dark-mode cards get a glass finish. /sectors cells fit on one line ("2↑ 28↓ of 76", full sentence on hover), halving the table's height; /tools runs three across; the /forces cards three across | ui |
| #415 | **In-app light mode made readable.** Light is the app's default, but the base Streamlit theme is dark, so anything the product theme did not restyle stayed dark. A contrast scan of every product page found: the Advisor pilot price card white-on-white on /pricing (the $149 price was invisible); navy notice boxes on /alerts and /my-profile; near-black expander headers on /scenarios; the walk-forward chart on /evidence pale grey on white; footer links on /track-record and /model-validation at 1.9:1; a dark callout on /data-trust. All fixed; the scan now shows only two false positives | ui |
| #416 | **Data trust rewritten for the exposure product.** /data-trust (in the Research menu) still showed "43/47 available signals", provider circuits and Google Trends. It now shows how current the stored library is, every input the engine measures with a link to its published series (read from the engine, so it cannot drift), the second sources used to check readings (never to fill gaps) and the rules for when a source fails | trust |
| #417 | **Admin numbers corrected and the page redesigned.** Unique visitors were inflated: the admin counted every stored page view, including headless browsers and crawlers (device "bot"), the owner's marked browsers and signed-in visits, our checks and automated bursts, all of which the growth metrics already left out. Every admin visitor figure (Operations, Conversion Measurement, acquisition funnel) now goes through one `people_only` step and shows what it excluded. Revenue counted trial and comped Pro as paying and ignored the Advisor pilot; MRR is now paying Pro x $16-$20 (plan not stored) plus Advisor at $149 list, admins left out of user counts. Glass KPI tiles, theme-aware charts, readable Verified/Weekly email columns (they rendered blank) | trust |
| #418 | **Sliders and other accent controls in teal.** Streamlit's primaryColor was still the retired violet #6470F5, which newer sliders draw as an inline gradient CSS cannot recolour. It is now teal #0b7d6d, readable on both themes (3:1+ as a control, 4.5:1+ under white text) | ui |
| #419 | **Catalysts, step 1: the event calendar** (docs/CATALYSTS.md). Dates for 8 scheduled event types from official sources only: ALFRED first prints for CPI, jobs, PCE, GDP, retail sales and PPI (142 dates each since 2015; the 2025 shutdown's missing releases stay missing), 105 FOMC decisions from the Fed's pages (the 2020 emergency cuts flagged, notation votes out), 810 EIA crude reports. Every Fed target-rate change since 2015 (32) lines up with a decision in the calendar. Weekly refresh adds FRED's release schedule, cross-checked against ALFRED. Nothing ranked yet: step 2 measures **2026-12-08:** FOMC and EIA next dates live (Dec 9); the six data releases still show no next date, so the FRED schedule step did not land (FRED_API_KEY on the weekly-universe service, or the refresh failed: Render log `[calendar]`). /status now reports when the calendar and the catalyst reactions were last stored. | discovery |
| #420 | **Catalysts, step 2: what actually moves single stocks** (docs/RESEARCH_CATALYSTS.md). Event study on 938 stocks and funds, 2015-2026, beyond the market, weekday-matched placebo p-values. Calibrated against fake calendars: Holm alone let 1.9% of pairs through on meaningless dates, so the bar is Holm + p<=0.002 + range above 1.05x (0.55% false, 71% held up the next year vs 48%). Validated: jobs reports (3% false, 77% held up) and FOMC (3%, 70%); GDP provisional (80%, one test window); CPI, PCE, PPI, retail, EIA indistinguishable from noise per stock. Research only; nothing shown yet | discovery |
| #438 | **The page CSS is a cached file.** The product theme (70KB), report styles (40KB, sent twice on the main page), sign-in, chart and dashboard styles went over the websocket on every run of every page. `utils/css_files.py` writes each to Streamlit's own static folder under a content-hashed name (served `immutable, max-age=1yr`; a changed stylesheet is a new URL) and the page emits a `<link>` exactly where the `<style>` sat, so the cascade is unchanged; the build preloads them in `<head>`. Falls back to inline if a file cannot be written. Local, against main: websocket frames per first visit 222-252KB -> 67-84KB (-67 to -73%) on /, /stock, /upgrade-to-pro, /compare; page heights equal and screenshots pixel-identical in both themes. The top nav's 15KB stylesheet followed in #439 (`header.TOPNAV_CSS`, linked through st.markdown right before the nav, since st.html strips `<link>`; pixel-identical; live: all six sheets apply, frames main 115 -> 104KB, /stock 90 -> 78KB, /upgrade-to-pro 69 -> 57KB). **Verified live after deploy:** the five files are served `immutable` with the same hashes as the local build and preloaded in index.html; every sheet applies; main-page frames 268KB -> 115KB, /stock 90KB, /upgrade-to-pro 69KB. Builder time on a fast connection unchanged (3.7-4.6s); the saving is bytes on every page run, which matters most on phones and slow links | activation |
| #437 | **A faster app.** Measured live: the app (Oregon) and its database (us-east-1) are ~70ms apart, and the main page made four synchronous reads (~16 round trips) before the builder appeared, a 1.5s gap after the header. Those shared reads (stock library, count, newest report) are now kept per process for 5 minutes (`utils/read_cache.py`; empty/failed reads never kept; crons uncached); the stock page's two library reads are one. Websocket compression turned on but **not effective live**: Cloudflare in front of Render answers the handshake without permessage-deflate, so first-visit frames stay ~270KB (mostly repeated CSS; next lever: serve it as a cached static file). **Measured live after deploy: builder visible 3.8s on a warm server (4 runs, 3.79-3.90s), was 5.9-6.9s**; it now arrives in the first script run, before the cookie rerun | activation |
| #436 | **A shorter landing.** The stock map, "who moved", the free tools and the daily quiz (four sections) are one tabbed "Explore the whole market" block, every panel still in the HTML; "four ways to use it" folded into How it works; phones get compact steps and a two-column grid. Desktop 11,805 -> 9,136px (-23%), phone 19,736 -> 13,294px (-33%), local build | conversion |
| #435 | **Exposures in dollars on the hero.** The live X-ray now gives each force's typical weekly move in dollars on a chosen amount ($10,000 by default; $50k, $100k, $250k), in the headline ("about −$150 on $10,000") and beside every bar. Computed from the percentage as displayed so the two always agree; rounded to $10 at and above $100. Same past figure, not a forecast | conversion |
| #434 | **Advisor tier faded** (owner's call) until there are paying Pro users and a fuller product: the $149 card, the "Advisers first" pitch and the pilot FAQ are gone from the landing, the app's pricing page and the search snippet; Investor Pro is the featured plan on both; one quiet "Advising clients? Write to us" line remains. Existing advisor accounts keep working | positioning |
| #433 | **The landing's first screen is the product.** The hero was a static sample dated Nov 13; it is now the live Portfolio X-ray, rendered on the server with the starter mixes' readings (ISR, refreshed hourly), so real numbers are in the first HTML instead of after a client fetch; adding any ticker uses the full feed loaded in the background. Hero readable at ~0.4s on a phone, ~0.8s desktop (local build, 22KB gzipped HTML); the duplicate "Try it now" section removed | conversion |
| #430-432 | **Weekly job verified end to end on Render, then market research and a SWOT** (docs/MARKET_SWOT.md). Three manual runs: grow_universe retired (signal-era pre-warm that flooded logs and memory), each weekly job in its own process, no false failures, Yahoo retries, FRED upcoming dates only where they are this event's first prints; third run all green: 941 stocks current, catalysts 919, calendar from FRED. Research: no retail tool measures macro exposure per portfolio; advisor stress suites list from ~$300/mo. Acted on: landing "How it compares" by category and the out-of-sample record in the proof strip; app builder above the fold, tour one step shorter | conversion |
| #428-429 | **Render cleaned up and the stock library made to finish.** Read through the Render API (2026-12-09): 14 suspended jobs deleted (8 retired signal jobs removed from render.yaml first so a Blueprint sync cannot recreate them, and 6 already missing from it); Render now runs exactly the 10 services in render.yaml. Freshness watchdog passed 7 of 7 days; every other job succeeded all week. The library's passes stop on their memory guard after ~50 stocks, not 75, so 16 passes measured 787 of 941 and quit with 44 of 75 minutes unused; now 24 passes | reliability |
| #427 | **Sector-level rule, fixed before running, applied to all 11 bellwethers: nothing passes.** Financials on JPM's day: median 1.067x (range 1.03-1.13), p 0.005; misses p <= 0.002 and the 1.05x range bar, though later years held at 1.116x. AMZN/consumer misses only on p (0.004). The bar is not moved; nothing new shown | discovery |
| #426 | **Catalyst research on 21 years (2005-2026): quad witching, bellwether earnings.** Same conclusion as the 2015 run: only a company's own earnings pass per stock (97.6% held up over 15 test years). Quad witching is real but small (75% of stocks move more, median 1.08x) and not the expiry itself: the day before is as elevated, monthly expiries are calmer, MSCI rebalance days do not stand out; not shown. New lead: on JPM's report day the median financial stock moves 1.107x beyond the market vs at most 0.98x on fake calendars, and 1.085x in 2016-26 test years; needs a sector-level rule before it can be shown (docs/RESEARCH_CATALYSTS.md addendum) | discovery |
| #423-425 | **Catalyst jobs: checkable, lighter, and no longer killed.** /status shows when the calendar and the reactions were last stored (#423). Stocks the weekly job has not reached keep their research figures, each with its date (#424). The 2026-12-08 run was killed for memory at ~600 of 948 stocks: it ran inside run_group's process after five jobs, and Render counts both. Now passes in fresh processes, batches of 20, heap handed back after each, a guard on the pass plus its parents with room for a batch; unmeasurable stocks tried once a run. Bandwidth: each stock re-measured every four weeks, not weekly (~250MB a week of prices and SEC filing lists, now about a quarter); release dates from FRED's API in one small request per series when FRED_API_KEY is set (every ALFRED request from Render timed out) | reliability |
| #421 | **Catalysts, step 3: search and ranking, and step 2 corrected.** Building the ranking exposed that #420's jobs/FOMC/GDP "catalysts" were mostly companies' own earnings landing on those days every quarter. Earnings dates now come from each company's 8-K Item 2.02 on EDGAR with its acceptance time (named day 3.5x an ordinary move, the other day 1.1-1.6x) and are kept out of every macro figure; nine candidates added (claims, JOLTS, durables, housing, industrial production, new-home sales, Fed minutes, monthly and quarterly options expiry). Rerun: no economic release passes per stock; a company's own earnings do (97% of stocks, 0.2% on fake calendars, 98% held up over five later years, median 3.7x). The market itself clears only on jobs days (1.22x). Shipped: `/catalysts` (search a stock, fund or sector; earnings reaction vs all 837 stocks; sector counts against chance; coming events with the S&P 500's own reaction), a catalyst line on the stock page and public `/exposure` pages, public `/catalysts` hub, weekly `cron/measure_catalysts.py` | discovery |
| #372 | Fingerprint-game share cards (same as the quiz) | discovery |
| #371 | Landing "Today's challenge": the two daily games, with a returning player's streak and today's results (same browser store as the tool pages) | retention, activation |
| #370 | Quiz share cards: a result link (`/quiz?g=…&d=…`) previews as a card of the score and its squares (no spoilers); a native Share button on phones | discovery |
| #369 | "Since your last visit": stock pages remember the readings shown; on return a card on any page says how many changed (a link started/stopped holding up, or a held reading moved 0.5+ points), with the full list and "mark all as seen" on My list. Browser only | retention |
| #367 | Redesign of all ~600 public pages: the landing's navy-and-gold header band, numbers as a stat strip, no pill rows, softer cards, footnote-style disclaimers, gold primary buttons; the quiz as a game (progress segments, arrow tiles, verdict); a streak badge in the bar for returning learners; the weekly email as a brand panel | retention, activation |
| #366 | Marketing visitor ids hash the visitor, not the relay server; `returning` column | measurement |
| #365 | Growth report excludes scripted bursts (20+ page views in 5 min): scrapers and our own site checks (one logged 42 views in 56s). Force pages rendered once per data week (were 0.5–3.6s per request) | measurement, speed |
| #364 | X-ray share cards: a shared mix (`/xray?p=`) previews with its own title and a drawn card of its fingerprint; customers' email addresses masked in logs | discovery, trust |
| #363 | Weekly public email: sign-up box on Quiz/Guess/Learn/X-ray/What changed, double opt-in, scanner-safe confirm/unsubscribe, weekly "what moved" send. Dark until the SEO service has `RESEND_API_KEY` | retention |
| #362 | Fix #360's sender guard: it checked the raw variable and would have refused the working built-in sender | monetisation |
| #361 | IndexNow: announce the ~600 re-measured pages to Bing/Yandex/Seznam/Naver weekly | discovery |
| #360 | `tool_used` + `tool_users`; app noindex (crawler sessions); /go utm | measurement, cost |
| #359 | Real pages for SPY/VOO/IVV/VTI (were a JSON 404) and unmeasured tickers; stale notice | discovery, trust |
| #358 | Learning track: streaks, XP, levels, five-step path | retention |
| #357 | Investor Pro exposure alerts | monetisation |
| #356 | Live X-ray in the landing hero | activation |
| #355 | Portfolio X-ray (click to add, balance, share link) | use |
| #353 | Bulk library read, 24h cache — Neon usage cut to ~half the free quota | cost |
| #344–#348 | Outage handling: 503 + Redis snapshot instead of errors | trust |

## Next experiments (each with the number it should move)

| # | Experiment | Metric | Needs |
|---|---|---|---|
| E0 | **Post the launch kit** (`docs/LAUNCH_KIT.md`): Show HN + three Reddit posts, accurate to today's product, built on measured hooks (only 28% of stock–force readings hold up; Financials mostly *fell* when yields rose) | site visitors, tool users | owner: posting from their accounts |
| E1 | Verify Google Search Console, submit the sitemap | impressions, indexed pages | owner: verification code |
| E2 | ~~Email capture on public tools~~ shipped #363; switch on with the owner action below | weekly subscribers (`public_subscribers`, status confirmed) | owner: one env var |
| E3 | ~~Share cards~~ shipped: X-ray mixes #364, quiz scores #370 | arrivals on `/xray?p=`, `/quiz?g=` | — |
| E4 | Sync the learning streak to an account | signups | — |
| E5 | Bing Webmaster Tools (confirms IndexNow pickup) | Bing indexed pages | owner: optional sign-in |

## Research loop

Each round: measure → research → bet → write the numbers that would prove the
bet wrong → check them → correct. Round 1 (Nov 22): `docs/RESEARCH_2026-11.md`
-- zero tool use despite rising traffic; bet on query-matched measured pages;
checks due Dec 1 and Dec 22.

## Owner actions (only the owner can do these)

- **Make site and app visitors one person:** Render → **unstructured-alpha-seo** →
  Environment → add `ANALYTICS_HASH_SALT` with the same value the app service has.
  Until then "crossed" (site → app) reads 0 whatever happens.
- **Switch on the weekly public email:** in Render, open **unstructured-alpha-seo** →
  Environment → add `RESEND_API_KEY` with the same value the app service uses. The
  sign-up box then appears on Quiz, Guess, Learn, X-ray and What changed. (It sends
  from brief@unstructuredalpha.com, already verified.)
- Send the Google Search Console verification code (a meta tag is a one-line change).
- Swap `DATABASE_URL` for the read-only login (scratchpad file from the Nov session).
- Opt in to the weekly email from your own account, so the first real send goes to you.

## Known debt (found, not yet fixed)

- `SHOW_HN_DRAFT.md`, `REDDIT_POSTS.md`, `PRODUCT_HUNT.md` (repo root) pitch the retired
  signals product; use `docs/LAUNCH_KIT.md` instead.
- `lifecycle` and `watchlist-insights` cron groups run daily and complete as no-ops
  (they serve the retired signals product; no Resend key). Candidates to retire.
- PSKY / KVUE no longer meet the two-year price rule; their pages now say so (#359).
