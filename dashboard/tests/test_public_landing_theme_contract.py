"""Prevent the separate public landing site from drifting from the app theme."""

from pathlib import Path


DASHBOARD = Path(__file__).resolve().parent.parent
WEB = DASHBOARD / "unstructured-alpha-web"
WORKFLOW = DASHBOARD.parent / ".github" / "workflows" / "quality-gate.yml"


def test_public_landing_uses_current_brand_and_product_facts():
    page = (WEB / "app" / "Landing.tsx").read_text(encoding="utf-8")
    layout = (WEB / "app" / "layout.tsx").read_text(encoding="utf-8")
    logo = (WEB / "public" / "logo.svg").read_text(encoding="utf-8")

    # The product is the exposure report; every factor it measures is named.
    for label in ("rates", "inflation", "dollar", "oil", "credit spreads"):
        assert label in page, f"landing no longer names the {label} exposure"
    assert "43 macro signals" not in layout
    assert "next/font/google" not in layout
    assert "#8b7cff" in logo
    assert not any(icon in page for icon in "⚡🔍📋📈🏭🔔📊🏦⚙️")


def test_public_landing_has_an_independent_ci_gate():
    workflow = WORKFLOW.read_text(encoding="utf-8")
    assert "public-landing:" in workflow
    assert "working-directory: dashboard/unstructured-alpha-web" in workflow
    assert "npm ci" in workflow
    assert "npm run lint" in workflow
    assert "npm run build" in workflow and "npm test" in workflow
