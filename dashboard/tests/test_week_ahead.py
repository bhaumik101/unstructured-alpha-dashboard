"""The week ahead: upcoming earnings and releases, with past reaction sizes. Never a forecast."""
import pathlib
import re
from datetime import date, datetime, timezone

import pytest

from utils import earnings_calendar as ecal
from utils import week_ahead as wa

ROOT = pathlib.Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 14)          # a Monday

SUMMARY = {"events": {
    "earnings": {"status": "validated"},
    "jobs": {"status": "not_shown", "market": {"ratio": 1.22, "lo": 1.08, "hi": 1.39, "p": 0.002},
             "forces": [{"force": "rates", "ratio": 1.45, "p": 0.0002}, {"force": "dollar", "ratio": 1.28, "p": 0.0008}]},
    "cpi": {"status": "not_shown", "market": {"ratio": 1.12, "lo": 0.95, "hi": 1.3, "p": 0.2},
            "forces": [{"force": "rates", "ratio": 1.22, "p": 0.001}]},
    # Nothing measured: must never appear.
    "claims": {"status": "not_shown", "market": {"ratio": 0.99, "lo": 0.9, "hi": 1.1, "p": 0.8}, "forces": []},
}}
CAL = {
    "jobs": [{"date": "2026-12-18", "kind": "scheduled"}, {"date": "2027-01-08", "kind": "scheduled"}],
    "cpi": [{"date": "2026-12-16", "kind": "scheduled"}, {"date": "2026-11-10", "kind": "released"},
            {"date": "2026-12-15", "kind": "released"}],          # a release row inside the window
    "claims": [{"date": "2026-12-17", "kind": "scheduled"}],
}
REACTIONS = {
    "NVDA": {"earnings": {"catalyst": True, "ratio": 4.19, "lo": 3.31, "hi": 5.13, "n_events": 51}},
    "KO": {"earnings": {"catalyst": False, "ratio": 1.1, "lo": 0.9, "hi": 1.3, "n_events": 40}},
}
READINGS = {"rates": {"impact": -0.66, "evidence": "clear", "evidence_label": "Clear"},
            "dollar": {"impact": 0.2, "evidence": "indistinct", "evidence_label": "Indistinct"}}
POSITIONS = [{"ticker": "NVDA", "weight_pct": 40}, {"ticker": "KO", "weight_pct": 20},
             {"ticker": "XOM", "weight_pct": 20}, {"ticker": "VTI", "weight_pct": 20}]
EARN = {"NVDA": {"date": "2026-12-17", "end_date": None, "confirmed": True},
        "KO": {"date": "2027-01-05", "end_date": "2027-01-09", "confirmed": False}}


def _build(days=7, **kw):
    args = dict(summary=SUMMARY, calendar=CAL, reactions=REACTIONS, earnings=EARN,
                names={"NVDA": "NVIDIA"}, funds=["VTI"])
    args.update(kw)
    return wa.build(POSITIONS, READINGS, TODAY, days, **args)


# ── the source ──────────────────────────────────────────────────────────────

def _yahoo(dates, estimate):
    e = {"earningsDate": [{"raw": d} if isinstance(d, int) else {"fmt": d} for d in dates]}
    if estimate is not None:
        e["isEarningsDateEstimate"] = estimate
    return {"quoteSummary": {"result": [{"calendarEvents": {"earnings": e}}], "error": None}}


def test_parse_a_confirmed_date_and_an_estimated_window():
    assert ecal.parse(_yahoo(["2026-12-17"], False)) == {"date": "2026-12-17", "end_date": None, "confirmed": True}
    assert ecal.parse(_yahoo(["2027-01-09", "2027-01-05"], True)) == {
        "date": "2027-01-05", "end_date": "2027-01-09", "confirmed": False}
    assert ecal.parse(_yahoo(["2027-01-05"], None))["confirmed"] is None


def test_an_epoch_is_read_as_a_new_york_date():
    after_close = int(datetime(2026, 1, 28, 1, 0, tzinfo=timezone.utc).timestamp())   # 8pm NY, Jan 27
    assert ecal.parse(_yahoo([after_close], False))["date"] == "2026-01-27"


@pytest.mark.parametrize("payload", [None, {}, {"quoteSummary": {"result": []}}, _yahoo([], False),
                                     {"quoteSummary": {"result": [None]}}])
def test_nothing_published_is_nothing(payload):
    assert ecal.parse(payload) is None


def test_refresh_never_invents_and_never_erases_on_a_failure():
    from sqlalchemy import delete
    from utils import db
    db.init_db()
    with db.engine.begin() as conn:
        conn.execute(delete(db.earnings_upcoming))
    answers = {"AAA": _yahoo(["2026-12-20"], False), "BBB": None, "CCC": _yahoo([], False)}
    stats = ecal.refresh(["aaa", "BBB", "CCC"], get=answers.get, pause=0, sleep=lambda s: None)
    assert stats == {"asked": 3, "stored": 1, "none": 1, "failed": 1, "stopped": 0, "confirmed": 0}
    rows = ecal.all_rows(cached=False)
    assert set(rows) == {"AAA"} and rows["AAA"]["confirmed"] is True
    # A failed fetch keeps the stored row; an answer with no date removes it.
    ecal.refresh(["AAA"], get=lambda t: None, pause=0)
    assert "AAA" in ecal.all_rows(cached=False)
    ecal.refresh(["AAA"], get=lambda t: _yahoo([], False), pause=0)
    assert "AAA" not in ecal.all_rows(cached=False)


def test_a_past_date_is_not_upcoming_and_stalest_goes_first():
    rows = {"A": {"date": "2026-12-13"}, "B": {"date": "2026-12-14"}}
    assert set(ecal.upcoming(["a", "b", "c"], TODAY, rows)) == {"B"}


# ── what goes in ────────────────────────────────────────────────────────────

def test_earnings_inside_the_window_with_reaction_only_where_it_counts():
    r = _build(28)
    earn = {i["ticker"]: i for i in r["items"] if i["kind"] == "earnings"}
    assert set(earn) == {"NVDA", "KO"}
    assert earn["NVDA"]["reaction"]["ratio"] == 4.19
    assert earn["KO"]["reaction"] is None and earn["KO"]["measured"]
    assert "has not been measurably larger on its earnings days" in wa.earnings_text(earn["KO"])
    assert "its move beyond the S&P 500 was 4.19× an ordinary day's" in wa.earnings_text(earn["NVDA"])
    assert "Yahoo's estimate" in wa.earnings_text(earn["KO"])
    assert "confirmed by the company" in wa.earnings_text(earn["NVDA"])


def test_the_free_week_ends_on_day_seven():
    seven = _build(7)
    assert {i.get("ticker") for i in seven["items"] if i["kind"] == "earnings"} == {"NVDA"}
    assert [i["date"] for i in seven["items"] if i["kind"] == "release"] == ["2026-12-16", "2026-12-18"]
    assert seven["end"] == "2026-12-20"
    assert "2027-01-08" in [i["date"] for i in _build(28)["items"]]


def test_funds_are_skipped_and_a_stock_without_a_date_is_named_not_estimated():
    r = _build(28)
    assert r["undated"] == ["XOM"]
    assert "VTI" not in r["undated"]
    # "on record", not "published": a company the daily job has not reached yet
    # may well have a published date.
    assert "No earnings date on record yet for XOM" in wa.html(r, pro=True)


def test_only_release_types_with_a_measured_effect_appear():
    assert set(wa.release_types(SUMMARY)) == {"jobs", "cpi"}
    assert all(i.get("event") != "claims" for i in _build(28)["items"])
    # A released (past) row is not a scheduled date.
    dates = [i["date"] for i in _build(28)["items"]]
    assert "2026-11-10" not in dates and "2026-12-15" not in dates


def test_a_force_is_paired_with_the_portfolio_only_where_its_reading_stands_up():
    jobs = next(i for i in _build(7)["items"] if i.get("event") == "jobs")
    by = {f["key"]: f for f in jobs["forces"]}
    assert by["rates"]["impact"] == -0.66 and by["rates"]["evidence"] == "Clear"
    assert by["dollar"]["impact"] is None
    assert wa.force_text(by["dollar"], "") == "This portfolio showed no clear link to the U.S. dollar."
    assert "−0.66%" in wa.force_text(by["rates"], "$66")


def test_the_sentences_say_how_much_never_which_way():
    r = _build(28)
    text = re.sub(r"<[^>]+>", " ", wa.html(r, pro=True) + wa.email_html(r))
    assert "It is not a forecast" in text
    banned = re.compile(r"\b(will|expect(?:ed)? to (?:rise|fall)|likely|predict|forecasts?\b(?! *\.)|buy|sell|should)\b", re.I)
    hits = [m.group(0) for m in banned.finditer(text.replace("It is not a forecast", ""))]
    assert not hits, hits


def test_pro_sees_four_weeks_and_free_is_told_what_pro_adds():
    free = wa.html(_build(7), pro=False)
    assert "next 7 days" in free and "Investor Pro shows four weeks ahead" in free
    pro = wa.html(_build(28), pro=True)
    assert "next 4 weeks" in pro and "Investor Pro" not in pro


def test_an_empty_week_says_so():
    r = wa.build([{"ticker": "VTI", "weight_pct": 100}], {}, TODAY, 7, summary={"events": {}}, calendar={},
                 reactions={}, earnings={}, funds=["VTI"])
    assert "Nothing scheduled in the next 7 days" in wa.html(r, pro=False)
    assert wa.email_teaser_html(r, "https://app") == ""


def test_for_report_survives_every_source_failing(monkeypatch):
    from utils import catalysts as cat, event_calendar as ec
    for mod, name in ((cat, "load_summary"), (cat, "load_reactions"), (ec, "calendar"), (ecal, "upcoming")):
        monkeypatch.setattr(mod, name, lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    r = wa.for_report({"positions": POSITIONS, "portfolio": {"readings": READINGS}}, TODAY, 7)
    assert r["items"] == []


# ── where it shows ──────────────────────────────────────────────────────────

def test_the_report_page_shows_it_with_free_and_pro_horizons():
    page = (ROOT / "pages/60_Exposure_Report.py").read_text()
    assert "_wa.for_report(report, _wa.today_ny(), _wa.PRO_DAYS if is_pro else _wa.FREE_DAYS)" in page
    assert "_wa.html(_wa_result, pro=is_pro)" in page
    assert wa.FREE_DAYS == 7 and wa.PRO_DAYS == 28


def test_the_sunday_email_carries_it_for_pro_and_a_count_for_free(monkeypatch):
    from cron import send_exposure_weekly as job
    monkeypatch.setattr(ecal, "refresh", lambda *a, **k: {})
    monkeypatch.setattr(wa, "for_report", lambda report, today, days: _build(days))
    pro, free = job._week_ahead({}, True), job._week_ahead({}, False)
    assert "The weeks ahead" in pro and "NVDA" in pro
    assert "scheduled events in the next 7 days" in free and "NVDA" not in free
    from utils.exposure_email import build_weekly_email
    body = build_weekly_email("P", {"portfolio": {"readings": {}}}, week_ahead_html=pro)["html"]
    assert body.index("What changed") < body.index("The weeks ahead")


def test_the_daily_job_runs_in_the_health_group_and_fails_only_when_every_fetch_did(monkeypatch):
    from cron import refresh_earnings_calendar as job
    from cron.run_group import GROUPS
    assert "cron.refresh_earnings_calendar" in GROUPS["health"]
    monkeypatch.setattr(job, "targets", lambda: ["A", "B"])
    monkeypatch.setattr(ecal, "stalest", lambda t, n: t)
    monkeypatch.setattr(ecal, "refresh", lambda b: {"asked": 2, "stored": 0, "none": 0, "failed": 2})
    assert job.main() == 1
    monkeypatch.setattr(ecal, "refresh", lambda b: {"asked": 2, "stored": 1, "none": 0, "failed": 1})
    assert job.main() == 0


def test_the_next_event_after_the_window_is_named_but_not_listed():
    seven = _build(7)
    assert seven["next"]["date"] == "2027-01-05" and seven["next"]["ticker"] == "KO"
    assert all(i["date"] <= "2026-12-20" for i in seven["items"])
    assert "Next after this window: KO earnings, Tue Jan 5." in wa.html(seven, pro=False)
    # Further than 90 days is not "next".
    far = _build(7, earnings={"NVDA": {"date": "2027-06-01"}}, calendar={})
    assert far["next"] is None


def test_a_throttled_run_stops_instead_of_hammering():
    calls = []
    stats = ecal.refresh([f"T{i}" for i in range(320)], get=lambda t: calls.append(t), pause=0)
    assert len(calls) == ecal.MAX_FAILURES_IN_A_ROW == stats["asked"] == stats["failed"]
    assert stats["stopped"] == 1
    # Scattered failures are not throttling: the run carries on.
    flaky = iter([None] * (ecal.MAX_FAILURES_IN_A_ROW - 1) + [_yahoo([], False)] + [None] * 5)
    stats = ecal.refresh([f"T{i}" for i in range(17)], get=lambda t: next(flaky), pause=0)
    assert stats["asked"] == 17 and stats["stopped"] == 0


# ── the landing's live week ─────────────────────────────────────────────────

def test_the_landing_week_lists_only_confirmed_dates_with_a_measured_reaction():
    earn = {"NVDA": {"date": "2026-12-17", "confirmed": True},
            "KO": {"date": "2026-12-16", "confirmed": True},      # reaction does not clear the rule
            "MU": {"date": "2026-12-17", "confirmed": None},      # not confirmed: no headline
            "AMD": {"date": "2026-12-28", "confirmed": True}}     # outside the week
    reac = {**REACTIONS, "MU": REACTIONS["NVDA"], "AMD": REACTIONS["NVDA"]}
    w = wa.market_week(["NVDA", "KO", "MU", "AMD"], TODAY, summary=SUMMARY, calendar=CAL,
                       reactions=reac, earnings=earn, names={"NVDA": "NVIDIA"})
    assert [e["ticker"] for e in w["earnings"]] == ["NVDA"] and w["reporting"] == 1
    assert [r["label"] for r in w["releases"]] == ["Consumer prices (CPI)", "Jobs report"]


def test_landing_json_carries_the_week_and_drops_it_on_failure(monkeypatch):
    from utils import landing_data as ld
    monkeypatch.setattr(wa, "market_week", lambda *a, **k: {"earnings": [], "releases": [], "reporting": 0})
    assert "week" in ld.landing_data([])
    monkeypatch.setattr(wa, "market_week", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    assert "week" not in ld.landing_data([])


def test_the_landing_and_both_pricing_pages_sell_it():
    web = ROOT / "unstructured-alpha-web/app"
    landing = (web / "Landing.tsx").read_text()
    assert '<WeekAhead href={appUrl("/", "week_ahead")}' in landing
    assert "The weeks ahead: four weeks of earnings and releases, in your Sunday email" in landing
    assert "The weeks ahead: four weeks of earnings and releases, in your Sunday email" in (
        ROOT / "pages/65_Pricing.py").read_text()
    comp = (web / "WeekAhead.tsx").read_text()
    assert "it is not a forecast" in comp and "if (!week || (!week.earnings.length && !week.releases.length)) return null;" in comp
