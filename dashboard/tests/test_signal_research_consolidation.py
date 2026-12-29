"""Signal Research Center information architecture and lazy-loading guards."""

from pathlib import Path
from tests.conftest import query_param


DASHBOARD = Path(__file__).resolve().parent.parent


def _section_control(app):
    return next(
        control
        for control in app.radio
        if control.key == "signal_research_section_rail"
    )


def test_signal_research_default_is_fast_and_does_not_fetch_live_stack(
    app_test, monkeypatch
):
    import utils.signals_cache as signals_cache

    monkeypatch.setattr(
        signals_cache,
        "get_all_signal_scores",
        lambda: (_ for _ in ()).throw(
            AssertionError("overview must not fetch the live signal stack")
        ),
    )
    app = app_test("pages/51_Signal_Research.py")

    assert not app.exception
    assert _section_control(app).value == "Trust Overview"
    rendered = " ".join(element.value for element in app.markdown)
    rendered += " ".join(element.proto.body for element in app.get("html"))
    assert "The evidence behind the signal stack" in rendered
    assert "Composite models" in rendered


def test_signal_research_sections_render_independently(app_test, monkeypatch):
    import utils.signals_cache as signals_cache

    monkeypatch.setattr(signals_cache, "get_all_signal_scores", lambda: {})
    app = app_test("pages/51_Signal_Research.py")
    section = _section_control(app)

    for label, expected in (
        ("Validation", "Signal-level validation"),
        ("Track Record", "Timestamped calls and realized outcomes"),
        ("Data Quality", "Signal freshness"),
        ("Methodology", "How the signal stack works"),
    ):
        section.set_value(label).run()
        assert not app.exception, f"{label} failed: {list(app.exception)}"
        rendered = " ".join(element.value for element in app.markdown)
        rendered += " ".join(element.proto.body for element in app.get("html"))
        assert expected in rendered
        section = _section_control(app)


def test_overview_cards_open_their_research_section(app_test):
    app = app_test("pages/51_Signal_Research.py")
    button = next(
        button for button in app.button if button.key == "src_open_validation"
    )
    button.click().run()

    assert not app.exception
    assert _section_control(app).value == "Validation"
    assert any(
        "Signal-level validation" in element.value for element in app.markdown
    )
    assert query_param(app, "section") == "validation"


def test_signal_research_keeps_existing_short_deep_links(app_test):
    from streamlit.testing.v1 import AppTest

    page = DASHBOARD / "pages/51_Signal_Research.py"
    app = AppTest.from_file(str(page), default_timeout=120)
    app.session_state["user"] = {"id": 1, "email": "test@example.com"}
    app.session_state["_tier_1"] = "pro"
    app.session_state["_sync_done_1"] = True
    app.query_params["section"] = "data-quality"
    app.run()

    assert not app.exception
    assert _section_control(app).value == "Data Quality"


def test_redesigned_nav_leads_with_the_exposure_report_and_keeps_old_routes():
    """The 2026-09-14 redesign replaced the signal-first menus. Signal Research
    and its sibling pages left the visible nav but must stay routable."""
    import re

    header = (DASHBOARD / "utils/header.py").read_text(encoding="utf-8")
    app = (DASHBOARD / "app.py").read_text(encoding="utf-8")
    nav = header.split("def _render_topnav", 1)[1].split('<div class="ua-tnav-right">', 1)[0]

    top_level = re.findall(r'<a class="ua-tnav-item" href="(/[a-z0-9\-]*)"', nav)
    # "/compare" joined on 2026-09-27: current-against-proposed is the question
    # an adviser brings to a review, so it sits next to the report it compares.
    # "/alerts" moved under Account the same day. The bar is capped near 980px
    # at every desktop width, and with Compare added the link row needed 659px
    # in a 611px box -- measured -- so the right-hand cluster was pushed off
    # the bar on every desktop screen. A page whose own text says "nothing on
    # this page sends alerts yet" was the one that could give up its slot.
    # "/stock" joined on 2026-09-29: one company's exposure and stored history.
    # Measured: it needs 51-57px, which fits from 1060px up and overflowed a
    # 1024px screen by 33px until items tighten below 1100px (app_theme.py).
    # "/scenarios" joined on 2026-10-02: the stress test is the second question
    # an adviser asks. It took Methodology's slot rather than adding a sixth
    # (Methodology moved into the Research menu with the other evidence pages),
    # and "Scenarios" is two characters shorter, so the row is narrower than it
    # was at 1024px, not wider.
    # 2026-12-28: the Desk leads, because it is where the product ends in an
    # order; Compare, Catalysts and What changed moved under Explore, which
    # leaves the row one item shorter than it was.
    assert top_level == ["/desk", "/", "/stock", "/scenarios"]
    explore = nav.split('aria-controls="ua-drop-explore">Explore ', 1)[1].split("</div>", 1)[0]
    assert all(f'href="{h}"' in explore for h in ("/compare", "/catalysts", "/what-changed"))
    account_menu = nav.split('aria-controls="ua-drop-account">Account ', 1)[1]
    assert 'href="/alerts"' in account_menu, "alerts must stay reachable from the nav"

    research_menu = nav.split('aria-controls="ua-drop-research">Research ', 1)[1].split(
        "</div>\n    </div>", 1)[0]
    for link in ("/methodology", "/research", "/track-record", "/model-validation", "/data-trust"):
        assert link in research_menu

    for retired in ("/signal-dashboard", "/stock-recommender", "/power-supercycle", "/options-flow"):
        assert retired not in nav

    for compatibility_route in (
        'url_path="signal-research"',
        'url_path="how-signals-work"',
        'url_path="power-supercycle"',
        'url_path="model-validation"',
        'url_path="track-record"',
    ):
        assert compatibility_route in app
