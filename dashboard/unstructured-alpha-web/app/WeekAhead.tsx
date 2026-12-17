'use client';

// "The week ahead", live: which library stocks report earnings in the next 7 days on a
// date the company confirmed, how much bigger their earnings days have been than an
// ordinary day since 2015, and the economic releases the research measured. The product's
// recurring feature, shown on real data. From /landing.json (utils/week_ahead.market_week);
// hidden if the feed has nothing for the week -- never filled with an example.

import { useEffect, useState } from 'react';
import { getFeed, type Week } from './feed';

function day(iso: string): string {
  const d = new Date(`${iso}T00:00:00Z`);
  return Number.isNaN(d.getTime()) ? iso
    : d.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric', timeZone: 'UTC' });
}

export default function WeekAhead({ href, onOpen }: { href: string; onOpen: () => void }) {
  const [week, setWeek] = useState<Week | null>(null);
  useEffect(() => {
    let live = true;
    getFeed().then((d) => { if (live) setWeek(d?.week ?? null); });
    return () => { live = false; };
  }, []);
  if (!week || (!week.earnings.length && !week.releases.length)) return null;

  return (
    <section className="lp-section lp-tone" aria-labelledby="week-title">
      <div className="lp-wrap lp-split">
        <div>
          <p className="lp-kicker">The week ahead · live</p>
          <h2 id="week-title" className="lp-h2">What is coming that has moved your holdings before.</h2>
          <p className="lp-body">
            Every report lists the earnings dates and economic releases in the days ahead that have
            measurably moved its holdings, or the forces they are exposed to, and by how much in the
            past. How much, never which way: it is not a forecast.
          </p>
          <a href={href} onClick={onOpen} className="lp-btn lp-btn-secondary">See it for your portfolio</a>
          <p className="lp-small">Free: the next 7 days. Investor Pro: four weeks, in your Sunday email.</p>
        </div>
        <div className="lp-week">
          {week.earnings.length > 0 && (
            <>
              <h3 className="lp-live-h3">
                Reporting {day(week.start)} to {day(week.end)}, dates confirmed by the company
              </h3>
              <ol className="lp-live-list lp-week-list">
                {week.earnings.map((e) => (
                  <li key={e.ticker}>
                    <a href={`/exposure/${encodeURIComponent(e.ticker)}`}><b>{e.ticker}</b><span>{e.name}</span></a>
                    <span className="lp-week-day">{day(e.date)}</span>
                    <span className="lp-live-v">{e.ratio.toFixed(2)}×</span>
                  </li>
                ))}
              </ol>
              <p className="lp-small">
                × = how much bigger the stock&rsquo;s move beyond the S&amp;P 500 has been on its earnings days than on an
                ordinary day, since 2015. <a className="lp-textlink" href="/earnings">Every stock reporting in the next 30 days</a>
                {week.reporting > week.earnings.length && ` ${week.reporting} stocks with a measured reaction report this week; the largest are shown.`}
              </p>
            </>
          )}
          {week.releases.map((r) => (
            <p key={`${r.date}-${r.label}`} className="lp-body lp-week-release">
              <b>{day(r.date)} · {r.label}.</b> {r.lead}
            </p>
          ))}
        </div>
      </div>
    </section>
  );
}
