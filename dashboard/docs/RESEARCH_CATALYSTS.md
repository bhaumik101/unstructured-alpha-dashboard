# Catalysts, step 2: which scheduled events measurably move individual stocks

Research run 2026-12-06 (`scripts/study_catalysts.py`; engine `utils/event_study.py`;
dates from the step 1 calendar). Results are published whatever they show; the
app reads only `utils/data/catalyst_summary.json`, built from these runs.

## Question

On the days a scheduled event happens, does a stock move more **beyond the
market** than on ordinary days, and does that hold up on years the measurement
did not see? "Which way the event will turn out" is never asked.

## Method (and what had to change on the way)

| Choice | Why |
|---|---|
| Event day = first trading day on or after the release | every release lands before the 4pm close |
| Move = daily return less alpha + beta x S&P 500, fitted on ordinary days only | the events measured cannot shape the adjustment |
| Statistic = mean \|move\| on event days / on ordinary days, moves capped at the 99th percentile | **started as a median**, which the force check exposed: rates and spreads move in 0.01-point steps, so medians snapped to 1.00/1.33/2.00. The cap keeps a rare earnings-sized day from driving the mean |
| p-value from 5,000 placebo sets of ordinary days, same size and weekdays | no normality assumption; jobs reports are Fridays and volatility differs by weekday |
| Days where two major releases coincide are dropped | one event's effect is not credited to another |
| For the seven major releases, EIA Wednesdays count as ordinary | **first version** counted no Wednesday as ordinary, so FOMC (Wednesdays) and Wednesday CPI could not be weekday-matched; FOMC "reactions" fell from 205 stocks to 65 once fixed. EIA's own reaction cannot be separated from a Wednesday effect |
| Holm across the 8 event types per stock | many tests per stock |

## 1. Sanity check: do events move the forces they should?

Daily changes of the core forces, event days vs ordinary days (* p < 0.01):

| | CPI | Jobs | FOMC | EIA | GDP | PCE | PPI | Retail |
|---|---|---|---|---|---|---|---|---|
| 10-year yield | 1.24* | 1.47* | 1.17 | 1.00 | 1.11 | 0.95 | 1.02 | 1.17 |
| Inflation expectations | 1.21* | 1.08 | 1.08 | 0.96 | 1.03 | 1.01 | 0.94 | 1.06 |
| Dollar | 1.26* | 1.31* | 0.74 | 1.06 | 1.15 | 0.98 | 0.98 | 1.19 |
| Credit spreads | 1.28* | 1.18 | 1.27 | 1.00 | 1.10 | 0.96 | 1.00 | 1.06 |

CPI and jobs move rates and the dollar, as expected. The dollar series is a noon
fixing, so a 2pm FOMC decision shows up the next day there (stocks close at 4pm
and are aligned correctly). The calendar and engine find the known effects.

## 2. Is a "reaction" just noise? The null test

The whole pipeline was rerun on 10 fake calendars: the same number of dates per
year and weekday, drawn only from days with no real event, shared by every
stock, with real event days kept out of the baseline.

**First version was wrong**: fake dates were real dates shifted 5-25 days, and
with seven monthly releases plus a weekly report about a third of trading days
carry a real event, so shifted dates often landed on real FOMC or jobs days.

| Rule | Fake calendars (mean / worst) | Real calendar | Implied false share | Held up next year |
|---|---|---|---|---|
| Holm 5% alone | 1.9% / 4.1% | 6.9% | 28% | 64% |
| Holm + p <= 0.002 | 0.7% / 1.7% | 4.4% | 17% | 68% |
| **Holm + p <= 0.002 + range low end > 1.05x** | **0.55% / 1.2%** | **3.5%** | **16%** | **71% (median 1.17x)** |

Holm alone is not strict enough: stocks share dates, so a sector-wide move on
one fake date flags a whole sector and per-stock p-values understate the error.
The third rule is the one used (`event_study.P_MAX`, `LO_MIN`, `is_catalyst`).

## 3. Does it hold up? Walk-forward

Measured on the four years before each test year (2021-2025), with the market
adjustment and the cap from those years only; checked on the test year.
Pairs passing the rule held up (test-year ratio above 1x) **71%** of the time,
median 1.17x; pairs that did not pass, 48% (median 0.99x).

## 4. By event type

| Event | Real pairs passing | Fake | False share | Out of sample | Status |
|---|---|---|---|---|---|
| Jobs report | 7.1% | 0.20% | 3% | 77% of 136, median 1.28x, 5 windows | **validated** |
| FOMC | 5.1% | 0.15% | 3% | 70% of 63, median 1.34x, 4 windows | **validated** |
| GDP (first estimate) | 13.5% | 0.0% | ~0% | 80% of 92, median 1.55x, **1 window** | provisional |
| PCE | 1.0% | 0.36% | 36% | 61% of 70 | not shown |
| CPI | 1.0% | 1.42% | >100% | 75% of 40 | not shown |
| EIA crude | 0.5% | 0.35% | 70% | 65% of 80 | not shown |
| PPI | 0.0% | 1.07% | - | - | not shown |
| Retail sales | 0.5% | 0.51% | ~100% | - | not shown |

Status rule (`event_study.event_status`): validated needs a false share of 10% or
less, at least 50 out-of-sample pairs over at least 3 test windows, and 65% held
up; with fewer windows it is provisional. GDP has four releases a year, so it
needed 8-year training and 2-year test windows; the 2025-26 window had too few
usable releases after the shutdown bunched them with others.

**CPI is not a single-stock catalyst by this measure, though it plainly moves
rates and the dollar**: it moves the whole market, and the market adjustment
removes a shared move. That is what the market row is for.

## 5. The market's own reaction (S&P 500)

| | Jobs | FOMC | CPI | PCE | PPI | GDP | Retail | EIA |
|---|---|---|---|---|---|---|---|---|
| Ratio | 1.23 | 1.24 | 1.13 | 1.11 | 1.09 | 1.07 | 1.06 | 0.99 |
| 90% range | 1.08-1.38 | 1.00-1.51 | 0.96-1.29 | 0.96-1.27 | 0.92-1.26 | 0.84-1.31 | 0.88-1.24 | 0.90-1.09 |
| p | 0.008 | 0.04 | 0.08 | 0.13 | 0.18 | 0.36 | 0.27 | 0.60 |

Over 2015-2026 only jobs days clear 5% for the index, and none clears a Holm
correction across eight types: the index-level effects are modest, and are shown
as such.

## What step 3 may show

Per stock: reactions passing the rule for **validated** event types (jobs, FOMC),
GDP marked provisional, each with its ratio, 90% range and next date; per event
type, the S&P 500's own reaction with its range. Nothing for CPI, PCE, PPI,
retail sales or EIA at the single-stock level. Never which way an event will
turn out.

## Limits

* Earnings days are not yet excluded (step 4); the cap limits their influence.
* EIA's reaction cannot be separated from a Wednesday effect.
* 2015-2026 includes 2020 and 2022, unusual years for rates.
* A stock with fewer than 24 usable event days gets no figure.
