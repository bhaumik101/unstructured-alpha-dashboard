# Catalysts: which scheduled events measurably move individual stocks

Research rerun 2026-12-07 (`scripts/study_catalysts.py`; engine `utils/event_study.py`,
`utils/catalysts.measure_ticker`; dates from `utils/event_calendar.py` and, for
earnings, `utils/earnings_dates.py`). It replaces the 2026-12-06 run, whose
headline did not survive the check described in section 1. Results are published
whatever they show; the app reads only `utils/data/catalyst_summary.json`.

## Result in one paragraph

With each company's own earnings days kept out, **no scheduled economic release
is a reliable single-stock catalyst** by our rule: not the jobs report, not Fed
decisions, not CPI, nor any of the nine candidates added in this run. The one
catalyst that passes for individual stocks is **the company's own earnings**:
97% of stocks react measurably, only 0.2% of fake earnings calendars pass, and
the reaction held up in each of five later years (98% of 3,235 stock-years,
median 3.7x an ordinary day). The market as a whole reacts clearly to one
release: the jobs report (S&P 500 1.22x an ordinary day, range 1.08-1.39x).

## 1. What changed, and why the 2026-12-06 result was withdrawn

Building the ranking (step 3), the stocks flagged for GDP, FOMC and jobs days
looked wrong: META, NOW and ALGN report after Wednesday's close, so their
reaction lands on Thursday, which in earnings season is GDP day; ADP reports on
Wednesdays, like the Fed; DOCU, BILL and MSI report after Thursday's close into
jobs-report Fridays. Companies report in the same week every quarter, so the
year-ahead check repeated the overlap and called it "held up".

| | 2026-12-06 (earnings days in) | 2026-12-07 (earnings days out) |
|---|---|---|
| Passing pairs that held up the next year | 71%, median 1.17x | 58%, median 1.06x |
| Jobs report | validated (77% held up) | not shown (60%, false share 11%) |
| FOMC | validated (70%) | not shown (false share 63%) |
| GDP | provisional (80%, 1 window) | not shown (4 pairs) |

The 71% headline was mostly earnings recurring in the same weeks.

## 2. Earnings dates

Source: each company's Form 8-K Item 2.02 ("Results of Operations") on EDGAR,
with EDGAR's acceptance timestamp. The reaction day is the filing day if it was
accepted before the 4pm New York close, otherwise the next trading day; the
exclusion window is the filing day and the next, because some companies file
the 8-K an hour or more after their press release.

Check on 42,824 filings, the stock's move beyond the market over its median day:

| Filed | Named day | Other day of the window |
|---|---|---|
| Before the close (22,228) | 3.45x | 1.58x (the next day carries follow-through) |
| After the close (20,596) | 3.50x | 1.12x (the day before the release) |

Coverage rule (`earnings_dates.coverage_ok`): filings for at least 80% of the
quarters traded and at least two in every full year, measured from the first
filing under the current SEC registrant (a new holding company starts a new
record: Alphabet 2015, Broadcom 2018, Disney 2019). 30 stocks fail (foreign
issuers filing 6-Ks, companies announcing results under another item such as
Exxon, recent listings) and are left unranked rather than measured with their
earnings days in.

## 3. Method

| Choice | Why |
|---|---|
| Event day = first trading day on or after the release | every release lands before the 4pm close |
| Move = daily return less alpha + beta x S&P 500, fitted on days with no monthly release and no earnings | the events measured cannot shape the adjustment |
| Statistic = mean \|move\| on event days / on ordinary days, capped at the 99th percentile (earnings uncapped) | rates move in 0.01-point steps, so medians snapped to a few values |
| p-value from 5,000 placebo sets of ordinary days, same size and weekdays | no normality assumption |
| The original seven releases drop days they share with each other; each candidate drops any day it shares with any release | a candidate never borrows another event's move, and mid-month candidates (housing, industrial production) do not cut retail sales' and GDP's samples (a first version of this run did, leaving retail with a third of its days) |
| The company's earnings window is left out of every macro figure | section 1 |
| Holm across all 17 macro types per stock | the stricter family: candidates cost the original releases power |
| Rule: Holm + p <= 0.002 + range low end > 1.05x | calibrated on fake calendars (section 5) |
| Training windows by frequency: monthly 4 years; eight a year (FOMC, minutes, monthly options expiration, earnings) 6 years; four a year (GDP, quad witching) 8 years with 2-year tests | each type needs 24 occurrences to be measured at all; set by frequency, not by results |

## 4. Sanity check: do releases move the forces they should?

Daily changes, event days vs ordinary days (* survives Holm across the 17 types):

| | CPI | Jobs | FOMC | GDP | PCE | PPI | Retail | Claims | Minutes | Quad witching |
|---|---|---|---|---|---|---|---|---|---|---|
| 10-year yield | 1.22* | 1.45* | 1.16 | 1.10 | 0.94 | 1.01 | 1.15 | 0.98 | 0.98 | 1.07 |
| Dollar | 1.24* | 1.28* | 0.73 | 1.14 | 0.96 | 0.96 | 1.17 | 1.04 | 0.94 | 0.88 |
| Credit spreads | 1.29* | 1.19 | 1.28* | 1.11 | 0.97 | 1.01 | 1.07 | 1.13 | 1.16 | 1.31 |

CPI and jobs move rates and the dollar, the Fed moves credit spreads: the
calendar and engine find the known effects. (The dollar series is a noon
fixing, so a 2pm FOMC decision lands the next day there.)

## 5. The null test and the rule

The whole pipeline on 10 fake calendars (same count per year and weekday, drawn
from days with no real event, shared by every stock; fake earnings dates per
stock), macro types only:

| Rule | Fake (mean / worst) | Real | Implied false share | Held up next year |
|---|---|---|---|---|
| Holm 5% alone | 1.42% / 2.91% | 2.02% | 70% | 50% |
| **Holm + p <= 0.002 + low end > 1.05x** | **0.54% / 1.37%** | **1.09%** | **49%** | **58% (median 1.06x)** |

Even under the strict rule, about half the macro reactions found would be
found on meaningless dates. That is why per-type status matters.

## 6. By event type

| Event | Real pairs passing | Fake | False share | Out of sample | Status |
|---|---|---|---|---|---|
| **Earnings (its own)** | 97.2% | 0.17% | ~0% | 98% of 3,235, median 3.71x, 5 windows | **validated** |
| Jobs report | 4.1% | 0.46% | 11% | 60% of 50, 3 windows | not shown |
| Quad witching | 5.3% | 0.0% | ~0% | none: 19 clean days in 8 years | not shown |
| CPI | 4.1% | 0.77% | 19% | 79% of 62 | not shown |
| FOMC | 1.6% | 0.97% | 63% | 79% of 24 | not shown |
| GDP | 1.3% | 0.0% | ~0% | 4 pairs, 1 window | not shown |
| Monthly options expiration | 1.0% | 0.0% | ~0% | 45% of 11 | not shown |
| PPI, PCE, retail, EIA, claims, JOLTS, durables, housing, industrial production, new-home sales, Fed minutes | 0-0.5% | 0-1.2% | high or undefined | at or below a coin flip | not shown |

Status rule (`event_study.event_status`), unchanged from 2026-12-06: false share
10% or less, at least 50 out-of-sample pairs over at least 3 windows, 65% held
up; fewer windows, provisional. Jobs misses on two counts by small margins; the
bar is not moved after seeing the result.

**Worth more work**: quad witching passes 5.3% of stocks against 0% on fake
calendars, the strongest macro-side signal, but third Fridays of quarter-end
months often share the day with housing starts or industrial production, leaving
too few clean days to test on later years.

## 7. The market's own reaction (S&P 500)

| | Jobs | FOMC | CPI | PCE | PPI | GDP | Retail | Quad witching |
|---|---|---|---|---|---|---|---|---|
| Ratio | 1.22 | 1.23 | 1.12 | 1.10 | 1.08 | 1.06 | 1.05 | 1.20 |
| 90% range | 1.08-1.39 | 0.99-1.49 | 0.95-1.31 | 0.94-1.27 | 0.93-1.26 | 0.84-1.31 | 0.89-1.23 | 0.87-1.53 |
| p | 0.002 | 0.016 | 0.06 | 0.09 | 0.15 | 0.34 | 0.26 | 0.13 |

Only the jobs report's range clears 1x.

## What the app shows (step 3)

Per stock: its earnings reaction with its range, how it compares with every
other stock measured, and its last report date (no official source publishes
future earnings dates yet). Per sector: how many stocks react, the median, and
the number expected by chance. For every release: the S&P 500's own reaction and
the next official date, marked "market only". Never which way.

## Limits

* Future earnings dates are not shown until a company-published source is validated.
* EIA's reaction cannot be separated from a Wednesday effect, nor claims' from a Thursday one.
* 2015-2026 includes 2020 and 2022, unusual years for rates.
* A stock with fewer than 24 usable event days gets no figure for that type.

## Addendum 2026-12-09: 21 years of data, quad witching, bellwether earnings

Rerun on 2005-2026 (`CATALYST_START=2005-01-01 scripts/study_catalysts.py`, same rules):
ALFRED first prints back to 2005 (claims from 2010, JOLTS from 2011 and PPI's current
series from 2015 have no earlier vintages; those gaps stay gaps), FOMC decisions from the
Fed's historical pages (minutes dates before 2011 are not listed there), 8-K Item 2.02
filings back to 2004, prices from 2005. The published summary stays on 2015-2026, the
window the weekly job measures; the longer run is a check of it.

**Same conclusion.** Only a company's own earnings pass per stock: 98% of stocks, 0.11%
on fake calendars, held up in 97.6% of 8,460 stock-years over 15 test years (median 3.7x).
Jobs reports now pass the fake-calendar test easily (false share 2%) but held up 62% over
14 test years, under the 65% bar; FOMC 62% over 13. At the market level both clear over
the longer window: FOMC days 1.25x (range 1.06-1.45), jobs 1.13x (1.02-1.24).

**Quad witching** (`scripts/study_quad.py`), each stock's move beyond the market, earnings out:

| Days | Median ratio | Stocks above 1x |
|---|---|---|
| Quarterly expiration (rule as published, 56 clean days) | 1.083 | 75% |
| Quarterly expiration (dropping only the original seven releases' days, 72) | 1.046 | 64% |
| The trading day before | 1.081 | 73% |
| The Monday after | 1.005 | 52% |
| Monthly expiration (options only, no index rebalance) | 0.935 | 25% |
| MSCI rebalance month-ends (Feb, May, Aug, Nov) | 0.96 | 37% |
| Other month-ends | 0.90 | 17% |

Real, small and steady (1.04 in 2005-11, 2012-18 and 2019-26), but not attributable to the
expiration itself: the day before is as elevated, monthly expirations are calmer than usual,
and MSCI rebalance days do not stand out. The quarterly expiration week also holds the Fed's
projection meetings and the index-futures roll. Only 2.7% of stocks clear the per-stock bar,
and too few clean days fit a training window to test them on later years. Not shown.

**Sector bellwether earnings** (`scripts/study_peers.py`): one hypothesis per stock, fixed
in advance: does it move beyond the market on the day its sector's largest company reports?

* Per stock: 2.9% pass on real dates vs 0.19% on fake calendars (Financials on JPM's day 9.0%
  vs 0.09%: C, BAC, KEY, RF, BNY, UBSI). But a 10-year window holds fewer than 24 clean report
  days for most banks (they report the same week, and their own windows are excluded), so the
  walk-forward has almost nothing to check; split in halves, 6 of the 7 stocks passing on
  2005-15 still reacted in 2016-26. Not shown: too few out-of-sample pairs.
* Per sector, median across its stocks, real dates vs 10 fake calendars: **Financials on JPM's
  day 1.107x vs at most 0.98x on any fake calendar, and 1.085x in the 2016-26 test years.**
  Industrials on CAT's day 1.076x vs 1.037x (test years 1.012x); Consumer Discretionary on
  AMZN's 1.114x vs 1.062x; Health Care on LLY's did not hold (0.947x); NVDA, GOOGL, WMT, PLD,
  NEE indistinguishable from fake dates. NVDA's report moves the whole market, which the
  market adjustment removes.

The big-bank report day is the strongest new lead. It is a claim about a sector, which the
per-stock status rule was not built for; showing it needs a sector-level rule fixed first
(many more fake calendars than 10, and its own test-year bar).

## Addendum 2026-12-09 (later): the sector-level rule, and the bellwether result under it

The bellwether lead above is a claim about a sector, so a sector-level rule was fixed
in `utils/event_study.py` (`sector_passes`, `sector_status`) before running it, and
applied to all 11 sectors (`scripts/study_sectors.py`, 2005-2026):

* figure: median across the sector's stocks (each with at least 12 report days) of each
  stock's ratio on the bellwether's report days, earnings windows and the original seven
  releases' days left out;
* p from 1,000 fake calendars per sector, shared by its stocks; range from resampling stocks;
* shown only if Holm across sectors at 5%, p <= 0.002 and range low end > 1.05x, and on
  rolling 10-year windows the rule passed at least 5 times with the next year's median above
  1x in at least 65% of them.

| Sector, bellwether | Median | 90% range | p | Holm | Test-year median (2015-25) | Status |
|---|---|---|---|---|---|---|
| Financials, JPM | 1.067 | 1.03-1.13 | 0.005 | yes | 1.116 | not shown |
| Consumer Discretionary, AMZN | 1.118 | 1.09-1.16 | 0.004 | yes | - | not shown |
| Industrials, CAT | 1.074 | 1.04-1.14 | 0.010 | no | 0.942 | not shown |
| Health Care, LLY | 1.058 | 1.02-1.13 | 0.038 | no | 1.054 | not shown |
| Utilities, NEE | 1.073 | 1.05-1.15 | 0.25 | no | 1.057 | not shown |
| Consumer Staples, WMT | 1.053 | 1.02-1.12 | 0.25 | no | 1.173 | not shown |
| Communication Services, GOOGL | 1.041 | 0.91-1.17 | 0.21 | no | - | not shown |
| Information Technology, NVDA | 0.984 | 0.96-1.01 | 0.41 | no | 0.964 | not shown |
| Real Estate, PLD | 0.970 | 0.94-1.00 | 0.68 | no | 0.799 | not shown |

Energy (XOM) and Materials (LIN) fail the earnings-coverage rule. Nothing passes. Counting
every financial stock with 12+ report days rather than only those with 24+ (as the first
look did) shrinks JPM's figure from 1.107x to 1.067x; it misses both p and the range bar,
and no 10-year training window cleared the bar first, though the following years' median
stayed above 1x (1.116). AMZN misses only on p (0.004). The bar is not moved after seeing
this; neither is shown.
