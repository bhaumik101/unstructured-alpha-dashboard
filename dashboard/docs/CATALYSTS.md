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
| Earnings (step 4) | to be validated before use | to be validated before use |

## Rules

1. **Ranking is measured, never assigned.** For a stock and an event type: on
   past event days, its move beyond the market compared with its ordinary
   days, with a 90% range from resampling. Which way it tends to go comes from
   the stock's measured exposure to the force the event moves.
2. **Ordinary days are the baseline**, so routine volatility is not counted as
   a reaction. Days with two events, and earnings days, are left out of a
   macro event's estimate.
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
   `utils/data/catalyst_summary.json`. Jobs reports and FOMC decisions are
   validated single-stock catalysts; GDP is provisional; CPI, PCE, PPI, retail
   sales and EIA are not distinguishable from noise at the single-stock level
   and are shown only as the market's own reaction.
3. **Ranking and search**: in the app, and public catalyst pages for stocks
   and sectors (next catalyst free, the full ranked list in Pro).
4. **Earnings**, once the date source is validated.
