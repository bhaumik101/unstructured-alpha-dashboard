# utils/evidence_page.py
# Unstructured Alpha — the track record as a public, crawlable page
#
# The in-app /evidence page needs a live Streamlit session, so it cannot be
# indexed, linked from a search result or opened by an adviser's compliance
# reviewer without signing in. This renders the same published study
# (utils/track_record.py, newest run in research_results) as plain HTML on the
# SEO service, with the same rules: every number is shown against the line
# that gives it meaning, a partial run says so, nothing is a forecast, and
# when no run exists the page says that and is not indexed.

from __future__ import annotations

from html import escape
from typing import Optional

from utils import exposure as ex
from utils.exposure_pages import _date, _shell, app_link, tool_header_html

_WF_CSS = """<style>
.wf-hero{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:12px 0 6px}
.wf-hero>div{background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:14px 16px;box-shadow:var(--shadow)}
.wf-hero b{display:block;font-size:var(--fs-stat);line-height:1.15;color:var(--ink)}
.wf-hero span{font-size:var(--fs-sm);color:var(--ink3)}
.wf-t td{white-space:nowrap}.wf-bar{display:inline-block;position:relative;width:110px;height:8px;border-radius:4px;
  background:var(--subtle);vertical-align:1px;margin-right:8px}
.wf-bar i{position:absolute;left:0;top:0;bottom:0;border-radius:4px;background:var(--accent)}
.wf-bar s{position:absolute;left:50%;top:-4px;bottom:-4px;width:2px;margin-left:-1px;background:var(--ink3)}
.wf-bar.mid i{background:#c4932f}.wf-bar.bad i{background:#c8505a}
@media (max-width:560px){.wf-bar{display:none}.wf-hero>div{padding:10px 12px}.wf-hero b{font-size:var(--fs-h2)}
  .wf-t th,.wf-t td{padding-left:8px;padding-right:8px}}
</style>"""

LABELS = (("clear", "Clear"), ("tentative", "Tentative"),
          ("indistinct", "Not distinguishable from zero"))


def _pct(x: Optional[float]) -> str:
    return "—" if x is None else f"{100 * x:.0f}%"


def _wf_bar(pct: Optional[int]) -> str:
    if pct is None:
        return "—"
    tone = "" if pct >= 70 else (" mid" if pct >= 55 else " bad")
    return f'<span class="wf-bar{tone}" aria-hidden="true"><i style="width:{pct}%"></i><s></s></span><b>{pct}%</b>'


def walkforward_html(s: Optional[dict] = None) -> str:
    """The walk-forward test the app's /evidence and /track-record draw, for the public page.

    Same file (utils/data/walkforward_summary.json), same numbers: how often a
    reading pointed the right way in the following year's big weeks, which the
    measurement never saw, against a coin flip.
    """
    from utils import record_pages as rp
    s = s or rp.load_summary()
    if not s:
        return ""
    t = s["tiers"]
    pool = lambda tier: rp.pooled(s, tier)  # noqa: E731
    weak = [t[k][e] for k in ("fund", "stock") for e in ("tentative", "indistinct")]
    weak_pct = round(100 * sum(r["hits"] for r in weak) / max(1, sum(r["big"] for r in weak)))
    years = []
    for y in s["by_year"]:
        rs = [y[k]["clear"] for k in ("fund", "stock")]
        years.append((y["year_end"], round(100 * sum(r["hits"] for r in rs) / max(1, sum(r["big"] for r in rs))), rs))
    per = [p for _, p, _ in years]
    hero = (f'<div class="wf-hero"><div><b>{pool("clear")}%</b><span>Clear readings that pointed the right way in '
            "the next year&#39;s big weeks</span></div>"
            f'<div><b>{weak_pct}%</b><span>weaker readings, the same test: about a coin flip</span></div>'
            f'<div><b>{min(per)}-{max(per)}%</b><span>Clear, in each of {len(per)} separate test years</span></div>'
            f'<div><b>{s["readings"]:,}</b><span>readings, {s["names"]["funds"]} funds and '
            f'{s["names"]["stocks"]} stocks</span></div></div>')
    year_rows = "".join(
        f'<tr><th scope="row">Year to {escape(_date(ye))}</th><td>{_wf_bar(rs[0]["pct"])}</td>'
        f'<td>{_wf_bar(rs[1]["pct"])}</td><td>{_wf_bar(p)}</td></tr>' for ye, p, rs in years)
    tier_rows = "".join(
        f'<tr><th scope="row">{name}</th><td>{_wf_bar(t["fund"][k]["pct"])}</td><td>{_wf_bar(t["stock"][k]["pct"])}</td>'
        f'<td>{_wf_bar(pool(k))}</td></tr>'
        for k, name in (("confirmed", "Clear, 5-yr confirmed"), ("clear", "Clear"),
                        ("tentative", "Tentative"), ("indistinct", "Not distinguishable from zero")))
    rated, few = rp.force_rates(s)
    force_rows = "".join(
        f'<tr><th scope="row">{escape(r["label"])}</th><td>{_wf_bar(r["pct"])}</td><td>{r["big"]:,}</td></tr>'
        for r in rated)
    thin = ("; ".join(f'{escape(r["label"].lower())} ({r["big"]} weeks)' for r in few))
    head = ('<thead><tr><th scope="col">{}</th><th scope="col">Funds</th><th scope="col">Stocks</th>'
            '<th scope="col">Together</th></tr></thead>')
    return (
        _WF_CSS + '<h2>Tested on weeks the measurement never saw</h2>'
        '<p class="lead" style="font-size:var(--fs-body)">For three separate years, every reading was measured on the three '
        'years before it, exactly as the product does. Then, in that year&#39;s biggest weeks for each force, we '
        'counted how often the move beyond the stock market and the other forces went the way the reading said. A '
        'coin flip scores 50%; the grey tick on each bar marks it.</p>' + hero +
        f'<div class="card wf-t" tabindex="0" role="region" aria-label="Clear readings by test year"><table>'
        f'{head.format("Clear readings")}<tbody>{year_rows}</tbody></table></div>'
        f'<div class="card wf-t" tabindex="0" role="region" aria-label="By evidence label" style="margin-top:12px">'
        f'<table>{head.format("Label")}<tbody>{tier_rows}</tbody></table>'
        '<div class="foot">5-yr confirmed: Clear again, the same way, when re-measured on five years of data.</div></div>'
        '<div class="card wf-t" tabindex="0" role="region" aria-label="Clear readings by force" style="margin-top:12px">'
        '<table><thead><tr><th scope="col">Clear readings of</th><th scope="col">Held up</th>'
        f'<th scope="col">Big weeks</th></tr></thead><tbody>{force_rows}</tbody></table>'
        + (f'<div class="foot">Too few big weeks to rate (under {rp.MIN_FORCE_WEEKS}): {thin}.</div>' if few else "")
        + '</div>')


def evidence_page_html(result: Optional[dict], base_url: str, app_url: str) -> str:
    canonical = f"{base_url}/evidence"
    title = "Does it hold up? The out-of-sample track record"
    wf = walkforward_html()
    og = f"{base_url}/og/evidence.png"
    if not result or not result.get("available"):
        desc = "The out-of-sample track record of the exposure readings has not been published yet."
        if wf:
            from utils import record_pages as rp
            desc = (f"Clear exposure readings pointed the right way in {rp.pooled(rp.load_summary(), 'clear')}% "
                    "of the next year's big weeks, on weeks the measurement never saw. Past results, not a forecast.")
        body = ('<nav class="crumb" aria-label="Breadcrumb"><a href="/">Home</a> › Track record</nav>'
                f'<h1>Does it hold up?</h1>' + wf +
                '<h2>The weekly S&amp;P 500 study</h2><p class="lead">It has not been published yet. It runs with the weekly '
                'measurement job, and this page shows its results, whatever they are, as soon as '
                'it finishes.</p>')
        return _shell(title, desc, canonical, {"@context": "https://schema.org", "@type": "WebPage",
                                               "name": title, "url": canonical},
                      body, app_url, robots="noindex, follow", og_image=og if wf else "")

    bl = result.get("by_label") or {}
    clear, zero = bl.get("clear") or {}, bl.get("indistinct") or {}
    stocks, universe = result.get("n_stocks", 0), result.get("universe") or result.get("n_stocks", 0)
    when = _date(str(result.get("computed_at") or "")[:10]) if result.get("computed_at") else "—"
    desc = (f"Of readings labelled Clear, {_pct(clear.get('same_direction'))} kept their direction "
            f"over the following year, against {_pct(zero.get('same_direction'))} for readings that "
            f"could not be told apart from zero — measured out of sample on {stocks:,} S&P 500 "
            "companies.")
    partial = ('<p class="caveat">This run stopped at its time limit before reaching the whole '
               'index, so these figures cover only the companies it reached.</p>'
               if result.get("stopped") else "")

    rows = "".join(
        f'<tr><th scope="row">{escape(name)}</th><td>{(bl.get(k) or {}).get("n", 0):,}</td>'
        f'<td><b>{_pct((bl.get(k) or {}).get("same_direction"))}</b></td>'
        f'<td><b>{_pct((bl.get(k) or {}).get("consistent"))}</b></td></tr>'
        for k, name in LABELS if bl.get(k))
    bf = result.get("by_factor") or {}
    force_rows = "".join(
        f'<tr><th scope="row"><a href="/forces/{f.key}">{escape(f.label)}</a></th>'
        f'<td>{(bf.get(f.key) or {}).get("n", 0):,}</td>'
        f'<td>{_pct((bf.get(f.key) or {}).get("same_direction"))}</td>'
        f'<td>{_pct((bf.get(f.key) or {}).get("consistent"))}</td></tr>'
        for f in ex.FACTORS)
    slope = result.get("shrinkage_slope")
    origins = result.get("origins") or []
    span = f"{_date(origins[0])} to {_date(origins[-1])}" if origins else "—"

    body = (
        '<nav class="crumb" aria-label="Breadcrumb"><a href="/">Home</a> › Track record</nav>'
        + tool_header_html("Does it hold up?", [f"Latest run {escape(when)}",
                                                f"{stocks:,} of {universe:,} S&amp;P 500 companies",
                                                "Published whatever it shows"],
                           'Every reading the product shows is measured on three years of weekly data. '
                           'This is how readings measured that way held up over the year that followed '
                           '— a year the first measurement never saw.')
        + wf + '<h2>The S&amp;P 500 study: did a reading last a year?</h2>'
        + partial +
        '<h2 style="font-size:var(--fs-lead)">Did the direction and the size last?</h2>'
        '<div class="card" tabindex="0" role="region" aria-label="Results by evidence label"><table><thead><tr><th scope="col">Label the reading carried</th>'
        '<th scope="col">Readings</th><th scope="col">Same direction a year later</th>'
        '<th scope="col">Consistent within the ranges</th></tr></thead>'
        f'<tbody>{rows}</tbody></table>'
        '<div class="foot">Same direction: a coin flip is 50%, so readings that are only noise '
        'should land near it. Consistent: the next-year reading agreed with the first within their '
        'combined 90% range; a perfectly stable relationship would reach about 90%.</div></div>'
        + (f'<p class="small" style="margin-top:10px">Carry-over at full size: {slope:.2f} '
           '(1.00 would mean readings did not shrink at all out of sample).</p>'
           if slope is not None else "") +
        '<h2>By force (Clear and Tentative readings)</h2>'
        '<div class="card" tabindex="0" role="region" aria-label="Results by force"><table><thead><tr><th scope="col">Force</th><th scope="col">Readings</th>'
        '<th scope="col">Same direction</th><th scope="col">Consistent</th></tr></thead>'
        f'<tbody>{force_rows}</tbody></table></div>'
        '<h2>How it was measured</h2>'
        f'<p class="lead" style="font-size:.95rem">{result.get("n_pairs", 0):,} reading pairs from '
        f'{stocks:,} companies, at {len(origins)} start dates every six months ({escape(span)}). At '
        f'each start date the five core forces were measured on the {result.get("then_weeks", 156)} '
        f'weeks before it, exactly as the product measures them, and again on the '
        f'{result.get("next_weeks", 52)} weeks after it. Pairs from neighbouring start dates share '
        'data, so they are not independent; the percentages are descriptive, not a significance '
        'test. The study reruns monthly and every run is kept.</p>'
        '<p class="caveat"><b>This describes the past, and it is not a forecast.</b> Nothing here '
        'is a recommendation to buy, sell or hold any security.</p>'
        f'<div class="actions"><a class="btn btn-primary" href="{escape(app_link(app_url, "/", canonical))}">Measure your own '
        'portfolio</a><a class="btn btn-secondary" href="/forces">Every economic force</a></div>')
    json_ld = {"@context": "https://schema.org", "@type": "Dataset", "name": title,
               "description": desc, "url": canonical,
               "dateModified": str(result.get("computed_at") or "")[:10] or None,
               "creator": {"@type": "Organization", "name": "Unstructured Alpha"}}
    return _shell(title, desc, canonical, {k: v for k, v in json_ld.items() if v}, body, app_url,
                  og_image=og if wf else "")
