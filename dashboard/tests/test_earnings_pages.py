"""Public earnings pages: the next date as published, and the measured move beyond the market. Not a forecast."""
import json
import pathlib
import re
from datetime import date

import pytest

from utils import earnings_pages as ep

ROOT = pathlib.Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 15)
NKE = {"catalyst": True, "ratio": 5.0, "lo": 4.06, "hi": 5.99, "n_events": 62}
KO = {"catalyst": False, "ratio": 1.1, "lo": 0.9, "hi": 1.3, "n_events": 40}
REACTIONS = {"NKE": {"earnings": NKE}, "KO": {"earnings": KO}, "MU": {"earnings": {**NKE, "ratio": 3.26}},
             "XOM": {"earnings": NKE}, "PEP": {"earnings": NKE}}
ROWS = {"NKE": {"date": "2026-12-17", "end_date": None, "confirmed": True},
        "MU": {"date": "2026-12-17", "end_date": None, "confirmed": True},
        "KO": {"date": "2027-01-05", "end_date": "2027-01-09", "confirmed": False},
        "AMD": {"date": "2026-12-20", "end_date": None, "confirmed": True},        # not measured: no page, not listed
        "XOM": {"date": "2027-02-01", "end_date": None, "confirmed": True},       # measured, beyond 30 days
        "PEP": {"date": "2026-12-10", "end_date": None, "confirmed": True}}       # measured, already past


def _ld(html):
    return json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1))


def test_a_stock_page_answers_both_questions_in_its_faq():
    html = ep.stock_page_html("NKE", "Nike, Inc.", "Consumer Discretionary", ROWS["NKE"], NKE, "2026-09-30",
                              (96, 918), "https://www.x", "https://app.x")
    assert "Thu Dec 17, 2026" in html and "Confirmed by the company" in html
    assert "move beyond the S&amp;P 500 was 5.00× an ordinary day&#x27;s" in html or \
           "move beyond the S&amp;P 500 was 5.00× an ordinary day's" in html
    assert "larger than 96% of the 918 stocks measured" in html and "Last reported Wed Sep 30, 2026" in html
    ld = _ld(html)
    assert ld["@type"] == "FAQPage" and len(ld["mainEntity"]) == 2
    assert ld["mainEntity"][0]["acceptedAnswer"]["text"].startswith("Thu Dec 17, 2026.")
    assert "not a forecast" in ld["mainEntity"][1]["acceptedAnswer"]["text"]


def test_an_estimate_is_labelled_and_no_date_is_never_invented():
    est = ep.stock_page_html("KO", "", "", ROWS["KO"], KO, None, None, "https://www.x", "https://app.x")
    assert "Between Tue Jan 5 and Sat Jan 9, 2027" in est and "has not confirmed it yet" in est
    assert "was not measurably larger than on an ordinary day" in est and "an ordinary day</h2>" not in est
    none = ep.stock_page_html("KO", "", "", None, KO, "2026-10-21", None, "https://www.x", "https://app.x")
    assert "Not published yet" in none and "no estimate is on record" in none


def test_the_hub_lists_measured_stocks_in_the_window_by_date_then_size():
    items = ep.hub_rows(ROWS, REACTIONS, {"NKE": "Nike, Inc."}, TODAY)
    assert [i["ticker"] for i in items] == ["NKE", "MU", "KO"]
    html = ep.hub_page_html(items, TODAY, "https://www.x", "https://app.x")
    assert html.count('class="ern-row"') == 3 and "AMD" not in html and "XOM" not in html and "PEP" not in html
    assert "not measurably larger" in html and "estimate" in html and "it is not a forecast" in html.lower()


def test_sitemap_lists_the_hub_and_one_page_per_measured_stock():
    urls = ep.sitemap_urls(["NKE", "KO"], "https://www.x", TODAY)
    assert "https://www.x/earnings</loc>" in urls[0]
    assert [u for u in urls if "/earnings/KO<" in u] and len(urls) == 3


# ── the routes ──────────────────────────────────────────────────────────────

@pytest.fixture
def client(monkeypatch):
    from fastapi.testclient import TestClient
    import seo.main as M
    from utils import catalysts as cat
    monkeypatch.setattr(M, "_get_engine", lambda: (None, None, None))
    monkeypatch.setattr(M, "_earnings_data", lambda: (ROWS, REACTIONS, {"NKE": ("Nike, Inc.", "Consumer Discretionary")}))
    monkeypatch.setattr(cat, "last_earnings", lambda s: "2026-09-30")
    import utils.week_ahead as wa
    monkeypatch.setattr(wa, "today_ny", lambda: TODAY)
    return TestClient(M.app)


def test_routes(client):
    r = client.get("/earnings/NKE")
    assert r.status_code == 200 and "Nike, Inc. (NKE) earnings" in r.text
    assert client.get("/earnings/nke", follow_redirects=False).headers["location"] == "/earnings/NKE"
    assert client.get("/earnings/AMD").status_code == 404           # no measured reaction: no page
    assert client.get("/earnings/../x").status_code == 404
    hub = client.get("/earnings")
    assert hub.status_code == 200 and "/earnings/NKE" in hub.text


def test_a_past_stored_date_is_not_shown_as_next(client, monkeypatch):
    import seo.main as M
    monkeypatch.setattr(M, "_earnings_data", lambda: (
        {"NKE": {"date": "2026-12-01", "end_date": None, "confirmed": True}}, REACTIONS, {}))
    assert "Not published yet" in client.get("/earnings/NKE").text


def test_www_forwards_both_and_the_pages_link_in():
    cfg = (ROOT / "unstructured-alpha-web/next.config.ts").read_text()
    assert '{ source: "/earnings", destination: `${SEO_ORIGIN}/earnings` }' in cfg
    assert '{ source: "/earnings/:symbol", destination: `${SEO_ORIGIN}/earnings/:symbol` }' in cfg
    ui = (ROOT / "utils/catalyst_ui.py").read_text()
    assert '<a href="/earnings/{escape(symbol)}">Next earnings date</a>' in ui and '<a href="/earnings">' in ui
    assert 'href="/earnings"' in (ROOT / "unstructured-alpha-web/app/WeekAhead.tsx").read_text()
