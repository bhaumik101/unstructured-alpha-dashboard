"""The crash test: the repair keeps its promise, and every copy of the arithmetic agrees."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from utils import action_plan as ap
from utils import crash_test as ct
from utils import desk_alerts as da

ROOT = Path(__file__).resolve().parent.parent
SRC, WEB = ROOT / "components" / "crash", ROOT / "unstructured-alpha-web" / "app"


def _accounts(n=40):
    rng = np.random.default_rng(8)
    for _ in range(n):
        ps = []
        for i in range(int(rng.integers(1, 7))):
            price, held = round(float(rng.uniform(5, 400)), 2), float(rng.integers(1, 200))
            if rng.random() < .2:
                held = round(held + .37, 4)
            r = {k: [1.0, *[round(float(x), 4) for x in np.cumprod(1 + rng.normal(-.03, .06, 12))]]
                 for k in ct.YEAR if rng.random() < .8}
            ps.append({"t": f"T{i}", "value": price * held, "held": held, "price": price, "r": r})
        yield ps


def _after(ps, sells):
    return [{**p, "value": p["value"] - sells.get(p["t"], 0)} for p in ps]


def test_the_repair_lands_inside_the_limit_on_every_day_of_the_crash():
    for ps in _accounts():
        for key in ct.YEAR:
            before = ct.worst(ps, key)["loss"]
            for mode in ("fewest", "even"):
                for share in (0, .2, .7, 1.0):
                    limit = before * share
                    o = ct.orders(ps, key, limit, mode)
                    assert o["loss"] <= limit + .02, (key, mode, share)
                    assert all(0 < x["shares"] <= x["held"] for x in o["orders"])
                    if share == 1.0:
                        assert not o["orders"]


def test_selling_the_least_never_moves_more_money_than_trimming_evenly_does_in_one_days_crash():
    for ps in _accounts():
        one_day = [{**p, "r": {k: [1.0, v[-1]] for k, v in p["r"].items()}} for p in ps]
        for key in ct.YEAR:
            limit = ct.worst(one_day, key)["loss"] * .5
            assert sum(ct.repair(one_day, key, limit, "fewest").values()) <= sum(ct.repair(one_day, key, limit, "even").values()) + .02


def test_a_holding_without_history_is_left_out_not_guessed():
    old = {"t": "OLD", "value": 600, "held": 6, "price": 100, "r": {"y08": [1, .5]}}
    new = {"t": "NEW", "value": 400, "held": 4, "price": 100, "r": {}}
    assert ct.worst([old, new], "y08")["loss"] == 300
    assert ct.crash_number([old, new])["coverage"] == .6
    assert ct.crash_number([{**new, "value": 900}, old]) is None          # under half: no number
    idx = pd.bdate_range("2020-02-19", "2020-03-23")
    df = pd.DataFrame({"SPY": np.linspace(300, 200, len(idx)), "IPO": np.linspace(10, 5, len(idx))}, index=idx)
    df.iloc[:3, 1] = np.nan
    assert "y20" in ct.paths_from(df)["SPY"] and ct.paths_from(df)["IPO"] == {}


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_browser_and_the_morning_email_give_the_same_trades(tmp_path):
    ps = list(_accounts())
    f = tmp_path / "r.mjs"
    (tmp_path / "engine.mjs").write_bytes((SRC / "crash-engine.js").read_bytes())
    f.write_text(f"import {{ crashNumber, orders, worst }} from './engine.mjs';\n"
                 f"const P = {json.dumps(ps)};\nconst K = {json.dumps(list(ct.YEAR))};\n"
                 "console.log(JSON.stringify(P.map((p) => [crashNumber(p), K.map((k) => ['fewest', 'even'].map((m) => "
                 "orders(p, k, worst(p, k).loss * .4, m).orders.map((o) => [o.t, o.shares])))])));")
    r = subprocess.run(["node", "--no-warnings", str(f)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    for p, (num, by_crash) in zip(ps, json.loads(r.stdout)):
        mine = ct.crash_number(p)
        assert (mine is None) == (num is None)
        if mine:
            assert mine["key"] == num["key"] and mine["loss"] == pytest.approx(num["loss"], abs=.01)
        for k, modes in zip(ct.YEAR, by_crash):
            for m, theirs in zip(("fewest", "even"), modes):
                o = ct.orders(p, k, ct.worst(p, k)["loss"] * .4, m)["orders"]
                assert [x["t"] for x in o] == [t for t, _ in theirs]
                assert [x["shares"] for x in o] == pytest.approx([n for _, n in theirs], abs=.0011)


def test_the_crash_dates_match_in_both_languages():
    js = (SRC / "crash-engine.js").read_text(encoding="utf-8")
    assert all(k in js and y in js for k, y, *_ in ct.CRASHES)


def test_the_landing_runs_the_apps_own_stage_on_whole_histories():
    for name in ("crash-engine.js", "crash-stage.js", "crash-stage.css", "crash-3d.js"):
        assert (SRC / name).read_bytes() == (WEB / "crash" / name).read_bytes(), f"copy components/crash/{name} to the landing"
    data = (WEB / "crashData.ts").read_text(encoding="utf-8")
    dates = {k: v.split() for k, v in re.findall(r'^  (y\d\d): "([^"]+)"', data, re.M)}
    for key, _y, _n, start, end in ct.CRASHES:                             # first and last day are the real ones
        assert (dates[key][0], dates[key][-1]) == (start[2:].replace("-", ""), end[2:].replace("-", ""))
    for t, body in re.findall(r'\{ t: "([A-Z]+)".*?c: \{ (.*?) \}', data):
        for k, v in re.findall(r'(y\d\d): "([^"]+)"', body):
            assert len(v.split()) == len(dates[k]) and v.startswith("1000 "), (t, k)


def test_pro_is_emailed_the_day_the_crash_passes_the_limit(monkeypatch):
    from utils import desk_store as ds
    saved = []
    monkeypatch.setattr(ds, "record_crash", lambda *a: saved.append(a))
    monkeypatch.setattr(ct, "history", lambda _t: {"paths": {"AAA": {"y08": [1.0, .4]}}})
    pos = [{"ticker": "AAA", "shares": 100.0, "price": 100.0, "value": 10_000.0, "is_fund": False}]
    today = date(2026, 12, 28)

    def run(limit):
        plan = {"actions": [], "priced": set(), "partial": []}
        da._crash(plan, pos, ap.Rules(max_crash_loss=limit).clean(), 0.0, 1, today)
        return plan["actions"]

    assert run(6_000) == [] and run(5_950) == [] and run(0) == []          # inside, a wobble, and no limit set
    a, = run(3_000)
    assert a["title"] == "Your 2008 crash loss is $6,000, over your $3,000 limit" and a["sells"] == ["50 AAA"]
    mail = da.build_email([a], {}, "https://app.x")
    assert mail["subject"] == a["title"] and "50 AAA" in mail["html"] and "not a forecast" in mail["html"]
    assert len(saved) == 3                                                  # the number is kept every morning


def test_returning_people_go_straight_to_the_app_and_can_get_back():
    proxy = (ROOT / "unstructured-alpha-web" / "proxy.ts").read_text(encoding="utf-8")
    splash = (ROOT / "scripts" / "inject_boot_splash.py").read_text(encoding="utf-8")
    assert 'cookies.get("ua_app")' in proxy and 'q.has("home")' in proxy and 'matcher: "/"' in proxy and "no-store" in proxy
    assert "document.cookie='ua_app=1; domain=.unstructuredalpha.com" in splash and r"unstructuredalpha\.com$" in splash
    from utils.report_ui import FOOTER_LINKS
    assert ("Home page", "https://www.unstructuredalpha.com/?home=1") in FOOTER_LINKS


def test_the_flat_view_survives_a_browser_without_webgl():
    js = (SRC / "crash-stage.js").read_text(encoding="utf-8")
    # On 2026-12-29 a browser that granted WebGL and drew nothing got a black landing with no headline.
    for f in ("components/crash/crash-stage.js", "components/forces/forces.js", "unstructured-alpha-web/app/HeroFall.tsx", "unstructured-alpha-web/app/CrashLab.tsx"):
        assert ".works()" in (ROOT / f).read_text(encoding="utf-8"), f
    hero = (ROOT / "unstructured-alpha-web/app/HeroFall.tsx").read_text(encoding="utf-8")
    assert hero.index(".works()") < hero.index("setLive(!!scene.current)")
    # The page wrapper is also called is-live, so a bare .is-live rule hid the headline on every machine.
    css = (ROOT / "unstructured-alpha-web/app/landing.css").read_text(encoding="utf-8")
    assert ".hf.is-live .hf-pin h1 { opacity: 0; }" in css and "} .is-live .hf-pin h1" not in css
    assert "getContext('webgl2')" in js and "onLost" in js and ".catch(() => {})" in js
    assert ".has-3d .cs-floor { display: none; }" in (SRC / "crash-stage.css").read_text(encoding="utf-8")


def test_coverage_is_the_share_of_holdings_and_never_rounds_a_gap_away():
    ps = [{"t": "A", "value": 997, "r": {"y08": [1, .5]}}, {"t": "B", "value": 3, "r": {}}]
    assert ct.coverage(ps, "y08") == .997 and ct.cover_pct(.997) == "99%" and ct.coverage(ps, "y20") == 0
    assert [ct.cover_pct(x) for x in (1.0, .84, .004, 0, .29)] == ["100%", "84%", "under 1%", "0%", "29%"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_both_languages_word_coverage_the_same(tmp_path):
    (tmp_path / "engine.mjs").write_bytes((SRC / "crash-engine.js").read_bytes())
    xs = [i / 997 for i in range(998)]
    f = tmp_path / "c.mjs"
    f.write_text(f"import {{ coverPct }} from './engine.mjs'; console.log(JSON.stringify({json.dumps(xs)}.map(coverPct)));")
    assert json.loads(subprocess.run(["node", "--no-warnings", str(f)], capture_output=True, text=True).stdout) == [ct.cover_pct(x) for x in xs]


def test_a_holding_with_a_size_but_no_price_lowers_coverage_and_is_never_sold():
    paths = {"AAA": {"y08": [1.0, .4]}}
    ps = ct.stage_positions([{"ticker": "AAA", "shares": 60, "price": 100}, {"ticker": "BBB", "shares": None, "price": None, "known_value": 4000.0}], paths)
    assert ct.coverage(ps, "y08") == .6 and [o["t"] for o in ct.orders(ps, "y08", 0)["orders"]] == ["AAA"]


def test_no_crash_number_and_no_trades_while_a_price_is_missing(monkeypatch):
    from utils import desk_store as ds
    monkeypatch.setattr(ds, "record_crash", lambda *a: pytest.fail("recorded a number for part of an account"))
    monkeypatch.setattr(ct, "history", lambda _t: {"paths": {"AAA": {"y08": [1.0, .4]}}})
    pos = [{"ticker": "AAA", "shares": 100.0, "price": 100.0}, {"ticker": "BBB", "shares": 5.0, "price": None}]
    plan = {"actions": [], "priced": set(), "partial": ["BBB"]}
    da._crash(plan, pos, ap.Rules(max_crash_loss=100).clean(), 0.0, 1, date(2026, 12, 28))
    assert plan["actions"] == [] and plan["priced"] == set()
