"""The 3D pane, pillars and cloud draw the engine's own readings and nothing else."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.test_exposure import _report
from utils import exposure as ex
from utils import forces_3d as f3

ROOT = Path(__file__).resolve().parent.parent
JS = (ROOT / "components" / "forces" / "forces.js").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def report():
    r = _report(holdings=[{"ticker": "TLT", "weight_pct": 60}, {"ticker": "XOM", "weight_pct": 40}])
    assert r["status"] == "ok"
    return r


def test_every_block_is_the_reports_own_reading(report):
    p = f3.push(report)
    assert [h["t"] for h in p["rows"]] == ["TLT", "XOM"] and sum(h["w"] for h in p["rows"]) == pytest.approx(100, abs=.1)
    for f in p["forces"]:
        assert p["total"][f["key"]]["v"] == pytest.approx(report["portfolio"]["readings"][f["key"]]["impact"], abs=1e-4)
        for c in report["contributions"].get(f["key"], []):
            h = next(x for x in p["rows"] if x["t"] == c["ticker"])
            assert h["r"][f["key"]] == {"v": pytest.approx(c["impact"], abs=1e-4), "e": c["evidence"]}
    sure = [abs(x["v"]) for h in p["rows"] for x in h["r"].values() if x["e"] in f3.SURE]
    assert p["top"] == (max(sure) if sure else 1.0)
    json.dumps(p, allow_nan=False)


def test_a_reading_lost_in_noise_is_drawn_flat_and_said_so():
    assert "r.e === 'clear' || r.e === 'tentative'" in JS and "no clear link" in JS and "could not be told apart from noise" in JS


def test_one_holding_is_pillars_with_ranges_not_a_pane():
    one = _report(holdings=[{"ticker": "XOM", "weight_pct": 100}])
    assert f3.push(one) is None
    p = f3.pillars(one, "XOM")
    for k, x in p["total"].items():
        assert x["lo"] <= x["v"] <= x["hi"] and p["top"] >= max(abs(x["lo"]), abs(x["hi"])) - 1e-9
    assert f3.pillars({"portfolio": {"readings": {}}}, "X") is None and f3.push({}) is None


def test_the_cloud_leaves_gaps_as_gaps():
    def s(i, v):
        return {"ticker": f"S{i}", "name": "N", "exposures": {k: {"impact": v, "evidence": "clear"} for k in ("rates", "oil")}}
    stocks = [s(i, i / 10) for i in range(30)] + [{"ticker": "NONE", "name": None, "exposures": {}}]
    p = f3.cloud(stocks)
    assert len(p["points"]) == 30 and p["points"][3]["v"][1] is None and p["points"][3]["c"] == [1, 0, 0, 1, 0]
    assert p["forces"][0]["span"] == 2.9 and f3.cloud(stocks[:5]) is None
    json.dumps(p, allow_nan=False)


def test_the_words_match_the_engines_moves_and_forecast_nothing():
    assert set(f3.SHORT) == set(f3.FALLS) == {f.key for f in ex.FACTORS}
    for f in ex.FACTORS:                                   # the falling phrase is the same size of move
        assert [w for w in f3.FALLS[f.key].split() if any(c.isdigit() for c in w)] == [w for w in f.shock_phrase.split() if any(c.isdigit() for c in w)]
    text = (JS + json.dumps(f3.FALLS)).lower()
    assert "typical move" in text and "will rise" not in text and "expected to" not in text


def test_both_pages_survive_a_broken_scene():
    for p, call in (("60_Exposure_Report.py", "_f3.push(report)"), ("69_Stock.py", "_f3.cloud(_library)"), ("69_Stock.py", "_f3.pillars(report, ticker)")):
        s = (ROOT / "pages" / p).read_text(encoding="utf-8")
        i = s.index(call)
        assert "try:" in s[i - 120:i] and "except Exception:" in s[i:i + 320], (p, call)
