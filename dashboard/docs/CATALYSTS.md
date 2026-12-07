# Catalysts — design

Search a stock, sector, fund or force and see the scheduled events that have
measurably moved it, ranked, with when each happens next. Built in four steps,
each verified before the next. Decided 2026-12-06.

## What a catalyst is here

A dated, scheduled event that has historically moved something the product
measures. Unscheduled news cannot be ranked in advance; the page says so.

| Event | Source of past dates | Source of upcoming dates |
|---|---|---|
| CPI, jobs report, PCE, GDP (first estimate), retail sales, PPI | ALFRED first prints: the first day a new period of the series appeared | FRED release calendar (FRED_API_KEY), cross-checked against the first prints |
| FOMC rate decisions | Federal Reserve calendar and historical pages; the statement date | Federal Reserve calendar |
| EIA crude inventories | EIA Weekly Petroleum Status Report archive | EIA release schedule (holiday shifts) |
| Jobless claims, JOLTS, durable goods, housing starts, industrial production, new-home sales (candidates, 2026-12-07) | ALFRED first prints | FRED release calendar |
| Fed meeting minutes (candidate) | Federal Reserve calendar pages ("Released ...") | not published ahead; shown once released |
| Options expiration, monthly and quarterly (candidates) | the OCC's third-Friday rule, moved before Good Friday and Juneteenth | the same rule |
| Earnings | the company's own Form 8-K Item 2.02 on EDGAR, with its acceptance time | not yet: no official source publishes future dates (step 4) |

## Rules

1. **Ranking is measured, never assigned.** For a stock and an event type: on
   past event days, its move beyond the market compared with its ordinary
   days, with a 90% range from resampling. Which way it tends to go comes from
   the stock's measured exposure to the force the event moves.
2. **Ordinary days are the baseline**, so routine volatility is not counted as
   a reaction. Days with two events, and the company's own earnings days (the
   8-K's acceptance day and the next), are left out of a macro event's
   estimate. A company whose earnings filings do not cover its history (a
   foreign issuer, one that announces results under another item) is left
   unranked rather than measured with its earnings days in.
3. **At least 24 past occurrences** before a figure is shown.
4. **Many event types per stock** are corrected for, as the core readings are.
5. **Tested on years it did not see**: measured on four years, checked on the
   fifth. Only event types that hold up are ranked, and the result is
   published either way.
6. **Never which way an event will turn out.** How much a stock has moved, and
   through which force. It is not a forecast.

## Steps

1. **Calendar** (this step): `utils/event_calendar.py`, the bundled history
   `utils/data/event_calendar.json.gz` (built by `scripts/build_event_calendar.py`),
   the `event_dates` table and `cron/refresh_event_calendar.py`. Checked by
   `tests/test_event_calendar.py`, including the Fed target-rate cross-check.
2. **Measurement and validation** (done 2026-12-06): `utils/event_study.py`,
   `scripts/study_catalysts.py`, results in `docs/RESEARCH_CATALYSTS.md` and
   `utils/data/catalyst_summary.json`. Rerun 2026-12-07 with earnings days kept
   out and nine candidate events: only a company's own earnings pass per stock;
   every economic release is shown as the market's own reaction only (the
   2026-12-06 jobs/FOMC result was earnings in disguise; see the write-up).
3. **Ranking and search** (2026-12-07): `utils/catalysts.py` (ranking, sector
   roll-up, next dates), `cron/measure_catalysts.py` (weekly, every stock, into
   `catalyst_reactions`; `utils/data/catalyst_reactions.json.gz` is the research
   run, read until the first weekly run), `pages/74_Catalysts.py` at `/catalysts`,
   a free next-catalyst line on the stock page and the public `/exposure` pages,
   and the public `/catalysts` hub. Earnings dates from EDGAR
   (`utils/earnings_dates.py`, bundled `utils/data/earnings_dates.json.gz`)
   were pulled forward from step 4, because the step 2 check found earnings
   moves inflating macro reactions (see RESEARCH_CATALYSTS.md).
4. **Earnings dates ahead**: past earnings are measured; a future date needs a
   source the company itself publishes, not yet chosen.
