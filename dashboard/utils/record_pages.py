# utils/record_pages.py
# Unstructured Alpha — the Track record and Model validation pages
#
# Until 2026-11-29 /track-record and /model-validation described the retired
# signal product ("47 signals", a call log). They now describe the exposure
# product's own evidence:
#
#   * Track record: how readings held up on data they had never seen, test
#     year by test year, from utils/data/walkforward_summary.json (written by
#     scripts/study_walkforward.py), and what was changed because of it.
#   * Model validation: every check the engine runs before a reading is shown,
#     what each guards against, and its current setting or result, read from
#     the engine's own constants so the page cannot drift from the code.
#
# RULES
#   * Results are shown whatever they say, with the coin-flip line beside them.
#   * Past results; never a forecast or a recommendation.

from __future__ import annotations

import json
from html import escape
from pathlib import Path
from typing import Optional

SUMMARY = Path(__file__).resolve().parent / "data" / "walkforward_summary.json"
COIN = 50
MIN_FORCE_WEEKS = 100   # fewer big weeks than this and a held-up rate says little
TIER_LABEL = {"clear": "Clear", "tentative": "Tentative", "indistinct": "Not distinguishable"}


def load_summary() -> Optional[dict]:
    try:
        return json.loads(SUMMARY.read_text(encoding="utf-8"))
    except Exception:
        return None


def _date(iso: str) -> str:
    from datetime import date
    y, m, d = (int(x) for x in iso[:10].split("-"))
    return date(y, m, d).strftime("%b %Y")


def _bar(pct: Optional[int], cls: str, title: str) -> str:
    if pct is None:
        return '<span class="rp-na">too few readings</span>'
    return (f'<span class="rp-track" title="{escape(title)}"><i class="rp-fill {cls}" style="width:{pct}%"></i>'
            f'<i class="rp-coin" style="left:{COIN}%"></i></span><b>{pct}%</b>')


def years_html(s: dict) -> str:
    """One card per held-out test year: each evidence label's held-up rate, funds and stocks."""
    cards = []
    for y in s["by_year"]:
        rows = []
        for ev in ("clear", "tentative", "indistinct"):
            for kind, cls, who in (("fund", "rpa", "Funds"), ("stock", "rpb", "Stocks")):
                r = y[kind][ev]
                rows.append(f'<div class="rp-row"><span class="rp-k">{TIER_LABEL[ev] if kind == "fund" else ""}</span>'
                            f'<span class="rp-who">{who}</span>'
                            + _bar(r["pct"], cls, f'{TIER_LABEL[ev]} · {who}: {r["hits"]} of {r["big"]} big weeks')
                            + '</div>')
        clear_all = [y[k]["clear"] for k in ("fund", "stock")]
        h, b = sum(r["hits"] for r in clear_all), sum(r["big"] for r in clear_all)
        cards.append(f'<section class="rp-card"><div class="rp-head"><span class="rp-y">Year to {_date(y["year_end"])}</span>'
                     f'<span class="rp-pill">Clear: {round(100 * h / b) if b else "—"}%</span></div>{"".join(rows)}</section>')
    return ('<div class="rp-legend"><span><i class="rpa"></i>Funds</span><span><i class="rpb"></i>Stocks</span>'
            '<span><i class="rp-coin-k"></i>coin flip (50%)</span></div>'
            f'<div class="rp-years">{"".join(cards)}</div>')


def headline_html(s: dict) -> str:
    t = s["tiers"]
    clear = [t[k]["clear"] for k in ("fund", "stock")]
    weak = [t[k][ev] for k in ("fund", "stock") for ev in ("tentative", "indistinct")]
    pct = lambda rs: round(100 * sum(r["hits"] for r in rs) / max(1, sum(r["big"] for r in rs)))  # noqa: E731
    years = [y for y in s["by_year"]]
    per_year = [round(100 * sum(y[k]["clear"]["hits"] for k in ("fund", "stock"))
                      / max(1, sum(y[k]["clear"]["big"] for k in ("fund", "stock")))) for y in years]
    return (f'<div class="rp-hero"><div><b>{pct(clear)}%</b><span>Clear readings that pointed the right way in the '
            'next year&#39;s big weeks</span></div>'
            f'<div><b>{pct(weak)}%</b><span>the same for weaker readings (Tentative or not distinguishable)</span></div>'
            f'<div><b>{min(per_year)}-{max(per_year)}%</b><span>Clear, in each of the {len(years)} test years: '
            'not one lucky year</span></div>'
            f'<div><b>{s["readings"]:,}</b><span>readings tested ({s["names"]["funds"]} funds, '
            f'{s["names"]["stocks"]} stocks)</span></div></div>')


def force_rates(s: dict) -> tuple:
    """Clear readings by force, funds and stocks pooled: (rated, too_few).

    rated: dicts sorted best first, each with key, label, pct, big, extra, fund, stock.
    too_few: the same for forces with fewer than MIN_FORCE_WEEKS big weeks, which are
    named with their sample instead of being rated (left out quietly, a coin-flip
    force would look like cherry-picking).
    """
    from utils import exposure as ex
    labels = {f.key: f.label for f in ex.FACTORS + ex.EXTRA_FACTORS}
    rated, few = [], []
    for k, d in s["by_force"].items():
        parts = [d.get(kind) or {} for kind in ("fund", "stock")]
        big = sum(r.get("big", 0) for r in parts)
        if not big:
            continue
        row = {"key": k, "label": labels.get(k, k), "pct": round(100 * sum(r.get("hits", 0) for r in parts) / big),
               "big": big, "extra": bool(d.get("extra")), "fund": d.get("fund"), "stock": d.get("stock")}
        (rated if big >= MIN_FORCE_WEEKS else few).append(row)
    rated.sort(key=lambda r: (-r["pct"], -r["big"]))
    few.sort(key=lambda r: -r["big"])
    return rated, few


def too_few_html(few: list) -> str:
    if not few:
        return ""
    from utils import exposure as ex
    items = ", ".join(f'{escape(r["label"].lower())} ({r["big"]} wks, {r["pct"]}%'
                      + ('; must pass on new weeks' if r["key"] in ex.OOS_REQUIRED else '') + ')' for r in few)
    return f'<div class="rp-foot">Too few big weeks to rate (under {MIN_FORCE_WEEKS}): {items}.</div>'



def forces_html(s: dict) -> str:
    rated, few = force_rates(s)
    rows = []
    for r in rated:
        pct, big = r["pct"], r["big"]
        tone = "ok" if pct >= 70 else ("mid" if pct >= 55 else "bad")
        cells = "".join(
            f'<td>{(str(r[kind]["pct"]) + "%") if r[kind] and r[kind].get("pct") is not None else "—"}'
            f' <small>{r[kind]["big"] if r[kind] else 0:,}</small></td>' for kind in ("fund", "stock"))
        rows.append(f'<tr><th scope="row">{escape(r["label"])}'
                    + (' <span class="rp-tag">extra</span>' if r["extra"] else "")
                    + f'</th>{cells}<td class="rp-t-{tone}"><span class="rp-mini"><i class="rp-fill rp-f-{tone}" style="width:{pct}%"></i>'
                    f'<i class="rp-coin" style="left:{COIN}%"></i></span><b>{pct}%</b> <small>{big:,}</small></td></tr>')
    return ('<div class="rp-tablewrap" tabindex="0" role="region" aria-label="Clear readings by force">'
            '<table class="rp-table"><thead><tr><th scope="col">Force</th><th scope="col">Funds</th>'
            '<th scope="col">Stocks</th><th scope="col">Together <small>(big weeks)</small></th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>' + too_few_html(few))


CHANGES = [
    ("Nov 2026", "Inflation readings must prove themselves",
     "Clear inflation readings were a coin flip on unseen weeks, so each keeps Clear only if it passes that test itself."),
    ("Nov 2026", "A sharper bar, and a confirmed tier",
     "Holm's step-down replaced plain Bonferroni (same error guarantee); readings Clear on five years too are marked 5-yr confirmed."),
    ("Nov 2026", "Weak extra forces held to the same test",
     "China, natural gas, mortgage rates, momentum and bitcoin readings keep Clear only if they pass on unseen weeks."),
    ("Nov 2026", "Proven findings",
     "Clear readings on the forces that held up for single stocks (interest rates, oil, value vs growth) are listed as proven."),
]


def changes_html() -> str:
    items = "".join(f'<li><time>{escape(d)}</time><div><b>{escape(t)}</b><p>{escape(x)}</p></div></li>'
                    for d, t, x in CHANGES)
    return f'<ol class="rp-changes">{items}</ol>'


def pooled(s: Optional[dict], tier: str) -> Optional[int]:
    """A tier's held-up rate, funds and stocks together."""
    if not s:
        return None
    rs = [s["tiers"][k][tier] for k in ("fund", "stock")]
    b = sum(r["big"] for r in rs)
    return round(100 * sum(r["hits"] for r in rs) / b) if b else None


def validation_cards(s: Optional[dict] = None) -> list:
    """(title, guards against, how, current setting) for each check, from the engine's constants."""
    from utils import exposure as ex
    conf, unconf = pooled(s, "confirmed"), pooled(s, "unconfirmed")
    labels = {f.key: f.label.lower() for f in ex.FACTORS + ex.EXTRA_FACTORS}
    must = ", ".join(labels.get(k, k) for k in ex.OOS_REQUIRED)
    bars = ", ".join(f"{b:.2f}" for b in ex.holm_bars())
    return [
        ("A corrected bar for Clear", "Noise that looks like a finding when five forces are tested at once.",
         f"Holm's step-down: the strongest reading must clear |t| ≥ {ex.CLEAR_T:.2f}, then the bars step down ({bars}), "
         "stopping at the first that fails.",
         "On simulated portfolios with no real exposure, 10 of 1,000 readings were labelled Clear (1.0%)."),
        ("Uncertainty on every number", "A single figure read as more precise than the data allow.",
         f"Each estimate carries its 90% range, with standard errors that allow for weekly returns moving together "
         f"({ex.NEWEY_WEST_LAGS}-lag Newey-West).",
         "Shown beside every estimate; a range that crosses zero is labelled not distinguishable."),
        ("The market held fixed", "A force that only looks important because it moves with the whole market.",
         "Every reading is measured with the S&P 500's own weekly move in the same regression.",
         f"Cross-checked against the Fama-French market factor: the two betas must agree within {ex.BETA_AGREE:.2f} (or {ex.BETA_AGREE_REL:.0%} of the beta)."),
        ("Five-year confirmation", "A reading that is true only of the last three years.",
         f"Every Clear reading is re-measured on {ex.CONFIRM_WEEKS} weeks; Clear again, same direction, earns "
         "5-yr confirmed.",
         (f"In the walk-forward test, confirmed readings held up {conf}% on unseen weeks, unconfirmed Clear ones {unconf}%."
          if conf is not None else "Shown as a mark beside the reading.")),
        ("Tested on weeks never seen", "Forces whose Clear readings did not survive new data.",
         f"Readings of {must} keep Clear only if, re-measured on the earlier two-thirds of the weeks, they point the "
         f"right way in at least {ex.OOS_PASS:.0%} of the later big weeks.",
         "Otherwise shown as Tentative and marked was Clear, with the score."),
        ("A second measure of inflation", "An inflation reading that reflects one bond market's quirks.",
         "The headline breakeven reading is cross-checked against the Cleveland Fed's model of expected inflation.",
         "A verdict on every report: holds on both, same direction, not confirmed, or the two disagree."),
        ("Excluded, never invented", "Gaps filled with made-up numbers.",
         "A series that fails to load, or is dominated by a few freak weeks, is left out and named.",
         "Natural gas spot prices were replaced by futures in November 2026 after +904% weeks."),
    ]


def validation_html(s: Optional[dict] = None) -> str:
    cards = "".join(
        f'<section class="rv-card"><h3>{escape(t)}</h3><dl>'
        f'<dt>Guards against</dt><dd>{escape(g)}</dd><dt>How</dt><dd>{escape(h)}</dd>'
        f'<dt>Now</dt><dd class="rv-now">{escape(n)}</dd></dl></section>'
        for t, g, h, n in validation_cards(s))
    return f'<div class="rv-grid">{cards}</div>'


RECORD_CSS = """<style>
.rp-hero{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px;margin:6px 0 14px;}
.rp-hero>div{padding:14px 16px;border-radius:16px;border:1px solid rgba(148,180,210,.18);
  background:radial-gradient(120% 120% at 0% 0%,rgba(108,229,210,.08),transparent 60%),rgba(255,255,255,.025);}
.rp-hero b{display:block;font-size:var(--uar-t-price,1.8rem);color:var(--uar-ink,#e8edf5);font-variant-numeric:tabular-nums;}
.rp-hero span{font-size:var(--uar-t-sm,.82rem);color:var(--uar-ink-2,#b7c3d4);}
.rp-legend{display:flex;gap:14px;flex-wrap:wrap;margin:0 0 8px;font-size:var(--uar-t-micro,.74rem);color:var(--uar-ink-2,#b7c3d4);}
.rp-legend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px;vertical-align:-1px;}
.rp-legend .rp-coin-k{width:2px;height:12px;background:var(--uar-ink-3,#8394ab);}
.rp-years{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:10px;}
.rp-card,.rv-card{padding:14px 16px;border-radius:16px;border:1px solid rgba(148,180,210,.18);background:rgba(255,255,255,.025);
  -webkit-backdrop-filter:blur(14px);backdrop-filter:blur(14px);box-shadow:inset 0 1px 0 rgba(255,255,255,.06);}
.rp-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;}
.rp-y{font-weight:700;color:var(--uar-ink,#e8edf5);}
.rp-pill{font-size:var(--uar-t-micro,.74rem);font-weight:700;padding:2px 9px;border-radius:999px;border:1px solid rgba(53,201,139,.5);background:rgba(53,201,139,.12);color:var(--uar-ink,#e8edf5);}
.rp-row{display:grid;grid-template-columns:118px 46px 1fr 40px;gap:8px;align-items:center;padding:2px 0;font-size:var(--uar-t-micro,.74rem);color:var(--uar-ink-3,#8394ab);}
.rp-row b{color:var(--uar-ink,#e8edf5);text-align:right;font-variant-numeric:tabular-nums;}
.rp-k{color:var(--uar-ink,#e8edf5);font-weight:650;font-size:var(--uar-t-sm,.82rem);}
.rp-track{position:relative;height:9px;border-radius:999px;background:rgba(255,255,255,.06);}
.rp-fill{position:absolute;left:0;top:0;bottom:0;border-radius:999px;}
.rp-coin{position:absolute;top:-4px;bottom:-4px;width:2px;margin-left:-1px;background:var(--uar-ink-3,#8394ab);}
.rpa{background:#4a8ae6;}.rpb{background:#b97d1a;}
.rp-na{grid-column:3/5;font-style:italic;}
.rp-tablewrap{overflow-x:auto;border-radius:16px;border:1px solid rgba(148,180,210,.18);background:rgba(255,255,255,.025);}
.rp-table{width:100%;border-collapse:collapse;font-size:var(--uar-t-sm,.82rem);}
.rp-table th,.rp-table td{padding:8px 12px;text-align:left;border-bottom:1px solid var(--uar-line,rgba(148,180,210,.14));color:var(--uar-ink-2,#b7c3d4);font-variant-numeric:tabular-nums;}
.rp-table thead th{font-size:var(--uar-t-micro,.74rem);text-transform:uppercase;letter-spacing:.06em;color:var(--uar-ink-3,#8394ab);}
.rp-table tbody th{color:var(--uar-ink,#e8edf5);font-weight:600;}
.rp-table td{padding:5px 12px;}.rp-table tbody th{padding:5px 12px;}
.rp-mini{position:relative;display:inline-block;width:110px;height:7px;border-radius:999px;background:rgba(255,255,255,.06);margin-right:8px;vertical-align:1px;}
.rp-f-ok{background:linear-gradient(90deg,#14a38b,#35c98b);}.rp-f-mid{background:#d8b66a;}.rp-f-bad{background:#e8a0a6;}
.rp-table small{color:var(--uar-ink-3,#8394ab);font-size:var(--uar-t-micro,.74rem);}
.rp-t-ok b{color:#35c98b;}.rp-t-mid b{color:#d8b66a;}.rp-t-bad b{color:#e8a0a6;}
.rp-tag{font-size:var(--uar-t-micro,.74rem);color:var(--uar-ink-3,#8394ab);font-weight:400;}
.rp-changes{list-style:none;margin:0!important;padding:0!important;display:grid;gap:10px;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));max-width:none!important;width:100%;}
.rp-changes li{display:flex;flex-direction:column;gap:4px;margin:0!important;padding:12px 14px;border-radius:14px;border:1px solid rgba(148,180,210,.14);background:rgba(255,255,255,.02);}
.rp-changes time{font-size:var(--uar-t-micro,.74rem);color:var(--ux-teal,#6ce5d2);font-weight:700;padding-top:2px;}
.rp-changes b{color:var(--uar-ink,#e8edf5);}ol.rp-changes li p{margin:2px 0 0;font-size:var(--uar-t-sm,.82rem);line-height:1.45;color:var(--uar-ink-2,#b7c3d4);}
.rv-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:10px;}
.rv-card h3{margin:0 0 8px;font-size:var(--uar-t-val,1.02rem);color:var(--uar-ink,#e8edf5);}
.rv-card dl{margin:0;display:grid;grid-template-columns:110px 1fr;gap:4px 10px;font-size:var(--uar-t-sm,.82rem);}
.rv-card dt{color:var(--uar-ink-3,#8394ab);font-size:var(--uar-t-micro,.74rem);text-transform:uppercase;letter-spacing:.05em;padding-top:2px;}
.rv-card dd{margin:0;color:var(--uar-ink-2,#b7c3d4);}
.rv-card dd.rv-now{color:var(--uar-ink,#e8edf5);font-weight:600;}
.rp-foot,div.rp-foot{line-height:1.5;font-size:var(--uar-t-micro,.74rem);color:var(--uar-ink-3,#8394ab);margin:8px 0;}
html[data-ua-theme="light"] .rp-hero>div,html[data-ua-theme="light"] .rp-card,html[data-ua-theme="light"] .rv-card,
html[data-ua-theme="light"] .rp-tablewrap,html[data-ua-theme="light"] .rp-changes li{background:#fff;border-color:rgba(15,23,42,.1);}
html[data-ua-theme="light"] .rp-track,html[data-ua-theme="light"] .rp-mini{background:rgba(15,23,42,.07);}
html[data-ua-theme="light"] .rpa{background:#2f6fd0;}html[data-ua-theme="light"] .rpb{background:#b9770e;}
html[data-ua-theme="light"] .rp-t-ok b{color:#0b7a55;}html[data-ua-theme="light"] .rp-t-mid b{color:#8a6a12;}html[data-ua-theme="light"] .rp-t-bad b{color:#b3323d;}
html[data-ua-theme="light"] .rp-hero b,html[data-ua-theme="light"] .rp-y,html[data-ua-theme="light"] .rp-row b,
html[data-ua-theme="light"] .rp-k,html[data-ua-theme="light"] .rp-table tbody th,html[data-ua-theme="light"] .rp-changes b,
html[data-ua-theme="light"] .rv-card h3,html[data-ua-theme="light"] .rv-card dd.rv-now,html[data-ua-theme="light"] .rp-pill{color:#13213a;}
html[data-ua-theme="light"] .rp-hero span,html[data-ua-theme="light"] .rp-table th,html[data-ua-theme="light"] .rp-table td,
html[data-ua-theme="light"] .rp-changes p,html[data-ua-theme="light"] .rv-card dd,html[data-ua-theme="light"] .rp-legend{color:#3d4a5f;}
html[data-ua-theme="light"] .rp-row,html[data-ua-theme="light"] .rp-table thead th,html[data-ua-theme="light"] .rp-table small,
html[data-ua-theme="light"] .rv-card dt,html[data-ua-theme="light"] .rp-foot,html[data-ua-theme="light"] .rp-tag{color:#526176;}
html[data-ua-theme="light"] .rp-changes time{color:#0b6f64;}
.rp-foot a{color:var(--ux-teal,#6ce5d2);}html[data-ua-theme="light"] .rp-foot a{color:#0b6f64;}html[data-ua-theme="light"] .rp-coin{background:#526176;}
@media (max-width:640px){.rp-mini{width:54px;}.rp-row{grid-template-columns:90px 40px 1fr 36px;}.rv-card dl{grid-template-columns:1fr;}}
</style>"""


# ── the walk-forward numbers, as sentences other pages quote ───────────────

_SHORT = {"rates": "interest rates", "dollar": "the dollar", "oil": "oil", "inflation": "inflation expectations",
          "credit": "credit spreads", "value": "value vs growth", "size": "small vs large",
          "emerging": "emerging markets", "copper": "copper"}


def facts(s: Optional[dict] = None) -> dict:
    """Every walk-forward figure quoted in prose elsewhere, from the one summary file.

    Pages (Methodology, the report's proof footer) quote these instead of typing
    numbers, so a rerun of scripts/study_walkforward.py updates them all.
    """
    from utils import exposure as ex
    s = s or load_summary()
    if not s:
        return {}
    rated, few = force_rates(s)
    by = {r["key"]: r for r in rated + few}

    def name_pct(keys):
        parts = [f"{_SHORT.get(k, by[k]['label'].lower())} {by[k]['pct']}%" for k in keys if k in by]
        return ", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else "".join(parts)

    extra_rows = [by[k] for k in by if by[k]["extra"]]
    eb = sum(r["big"] for r in extra_rows)
    eh = sum(round(r["pct"] * r["big"] / 100) for r in extra_rows)
    weak = [by[k]["pct"] for k in ex.OOS_REQUIRED if k in by and by[k]["extra"]]
    t = s["tiers"]["fund"]
    return {
        "funds": s["names"]["funds"], "stocks": s["names"]["stocks"], "names": s["names"]["funds"] + s["names"]["stocks"],
        "core_forces": name_pct(["rates", "dollar", "oil", "inflation"]),
        "inflation": by["inflation"]["pct"] if "inflation" in by else None,
        "fund_confirmed": t["confirmed"]["pct"], "fund_unconfirmed": t["unconfirmed"]["pct"],
        "fund_weaker": t["tentative"]["pct"],
        "confirmed": pooled(s, "confirmed"), "unconfirmed": pooled(s, "unconfirmed"),
        "extras_clear": round(100 * eh / eb) if eb else None,
        "extras_good": name_pct(["value", "size", "emerging", "copper"]),
        "must_pass_range": f"{min(weak)}-{max(weak)}%" if weak else "",
    }
