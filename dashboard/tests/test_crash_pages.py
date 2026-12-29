"""Public crash pages: the same figures as the crash test, and nothing where there is no figure."""

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from utils import crash_history as ch
from utils import crash_pages as cp
from utils import crash_test as ct

DAYS = pd.bdate_range("2007-10-01", "2026-12-24")
W, A = "https://www.x", "https://app.x"


def series(f=lambda i: 1.0, start="2007-10-01"):
    s = pd.Series([100 * f(i) for i in range(len(DAYS))], index=DAYS)
    return s[s.index >= start]


def dip(day_from, day_to, depth, back=400):
    a, b = DAYS.get_loc(pd.Timestamp(day_from)), DAYS.get_loc(pd.Timestamp(day_to))
    return lambda i: 1.0 if i <= a else 1 - depth * (i - a) / (b - a) if i <= b else min(1.0, 1 - depth + depth * (i - b) / back)


def test_figures_are_the_crash_tests_own():
    rng = np.random.default_rng(3)
    s = pd.Series(100 * np.cumprod(1 + rng.normal(0, .02, len(DAYS))), index=DAYS)
    m = series(dip("2007-10-09", "2009-03-09", .5))
    ours, theirs = ch.measure(s, m), ct.paths_from(pd.DataFrame({"X": s, "SPY": m}))["X"]
    assert set(ours) == set(theirs) == set(ct.YEAR)
    for k, path in theirs.items():
        assert ours[k]["end"] == path[-1] and ours[k]["low"] == min(path)
        assert ours[k]["path"][0] == [0, 1.0] and min(v for _, v in ours[k]["path"]) == pytest.approx(min(path), abs=1e-3)


def test_getting_back_is_the_first_close_at_or_above_the_start():
    f = dip("2007-10-09", "2009-03-09", .5)
    got = ch.measure(series(f), series(f))["y08"]
    assert got["low_day"] == "2009-03-09" and got["end"] == got["low"] == 0.5
    assert got["back"] == str(DAYS[DAYS.get_loc(pd.Timestamp("2009-03-09")) + 400])[:10]
    never = series(dip("2022-01-03", "2022-10-12", .3, back=10**6))
    assert ch.measure(never, series())["y22"]["back"] is None


def test_a_stock_that_wasnt_trading_has_no_figure():
    got = ch.measure(series(start="2019-01-02"), series())
    assert set(got) == {"y20", "y22", "y25"}
    halted = series()
    halted[(halted.index > "2020-02-25") & (halted.index < "2020-03-10")] = np.nan
    assert "y20" not in ch.measure(halted, series())


def _rec(**ends):
    return {"through": "2026-12-24", "crashes": {k: {"end": v, "low": min(v, 1.0), "low_day": "2020-03-20", "back": None if v < .5 else "2021-01-04",
                                                    "path": [[0, 1.0], [5, v]]} for k, v in ends.items()}}


MARKET = _rec(y08=.45, y18=.81, y20=.66, y22=.76, y25=.81)


def test_a_stock_page_answers_in_its_first_sentence_and_names_the_gap():
    page = cp.stock_crash_html("NEW", "New <Co>", _rec(y20=.4, y22=1.2), MARKET["crashes"], W, A)
    body = page.split("</head>")[1]
    assert "New &lt;Co&gt; (NEW) fell 60% in the 2020 Covid crash, from Feb 19, 2020 to Mar 23, 2020, while the S&amp;P 500 fell 34%." in body
    assert page.count("No prices for NEW from when this crash began") == 3 and "<Co>" not in body
    assert "+20%" in page and "Still not back to even" in page and 'href="https://app.x/desk?' in page
    assert f'<link rel="canonical" href="{W}/crash/NEW">' in page and "noindex" not in page


def test_lists_rank_by_the_same_window_and_admit_who_is_missing():
    every = {"SPY": MARKET, "FUND": _rec(y08=1.5), **{f"S{i}": _rec(y08=round(.02 * i + .1, 2)) for i in range(60)}}
    page = cp.crash_year_html("2008", every, {}, {f"S{i}": "Energy" for i in range(60)}, W, A, funds={"FUND"})
    held = page[page.index('id="held"'):page.index('id="fell"')]
    assert held.index("/crash/S59") < held.index("/crash/S58") and "FUND" not in held
    assert page.index("/crash/S0\"", page.index('id="fell"')) > 0
    assert "failed or were bought" in page and "noindex" not in page
    assert "Of 60 companies" in page and "15 rose" in page and "27 fell less" in page and "18 fell further" in page
    thin = cp.crash_year_html("2008", {"SPY": MARKET, "S1": _rec(y08=.5)}, {}, {}, W, A)
    assert "noindex" in thin and cp.sitemap_urls({"SPY": MARKET, "S1": _rec(y08=.5)}, W) == []
    urls = "".join(cp.sitemap_urls(every, W, {"FUND"}))
    assert f"{W}/crash/2008<" in urls and f"{W}/crash/2020<" not in urls and f"{W}/crash/S3<" in urls and "/crash/SPY" not in urls


def test_before_the_first_run_the_pages_say_so():
    for page in (cp.crash_hub_html({}, {}, W, A), cp.crash_year_html("2020", {}, {}, {}, W, A), cp.missing_html("ZZZ", W, A)):
        assert "noindex" in page
    assert cp.exposure_line_html("X", None, {}) == ""


def test_the_job_fills_in_and_never_stores_an_outage(monkeypatch):
    from cron import measure_crashes as job
    saved = {}
    keep = lambda rows, on, through: saved.update(rows) or len(rows)      # noqa: E731
    got = lambda ts, day: {t: series() for t in ts if t != "GONE"}        # noqa: E731
    st = job.run(["SPY", "A", "GONE"], {"A": "2026-12-20"}, date(2026, 12, 29), fetch=got, store=keep, rss=lambda: 0)
    assert set(saved) == {"SPY"} and st["no_prices"] == 1                 # A is fresh, GONE had nothing
    saved.clear()

    def down(ts, day):
        raise RuntimeError
    st = job.run(["A"], {}, date(2026, 12, 29), fetch=down, store=keep, rss=lambda: 0, sleep=lambda s: None)
    assert st["stopped"] == "no market prices" and not saved
    st = job.run(["A"], {}, date(2026, 12, 29), fetch=got, store=keep, rss=lambda: 999)
    assert st["stopped"] == "memory" and not saved


def test_the_job_runs_daily_and_the_pages_are_on_the_main_site():
    from cron.run_group import GROUPS
    assert "cron.measure_crashes" in GROUPS["health"]
    cfg = (Path(__file__).resolve().parent.parent / "unstructured-alpha-web" / "next.config.ts").read_text(encoding="utf-8")
    assert 'source: "/crash/:name"' in cfg and 'source: "/crash"' in cfg


def test_the_share_image_draws():
    from utils.og_image import crash_og_png
    assert crash_og_png("NVDA", _rec(y08=.2, y20=.9)["crashes"], MARKET["crashes"])[:4] == b"\x89PNG"


def test_a_copy_taken_mid_run_is_not_kept_all_day(monkeypatch):
    import time

    from seo import main as M
    monkeypatch.setattr(M, "_get_engine", lambda: None)
    monkeypatch.setattr(M, "_crash_names", lambda: {f"S{i}": "" for i in range(100)})
    db = {"S1": 1}
    monkeypatch.setattr(ch, "every", lambda: dict(db))
    M._exposure_cache.pop(("crashes",), None)
    assert len(M._crashes()) == 1
    db.update({f"S{i}": 1 for i in range(100)})
    assert len(M._crashes()) == 1                                   # the same hour
    at, val = M._exposure_cache[("crashes",)]
    M._exposure_cache[("crashes",)] = (time.monotonic() - 3700, val)
    assert len(M._crashes()) == 100                                 # an hour on, the whole set
    M._exposure_cache.pop(("crashes",), None)


def test_a_survivor_never_shows_a_total_loss():
    assert (cp.pct(.003), cp.moved(.003), cp.pct(.45), cp.pct(1.07)) == ("−99%", "fell 99%", "−55%", "+7%")
