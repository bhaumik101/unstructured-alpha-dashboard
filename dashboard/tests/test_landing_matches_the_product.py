"""The landing page sells what the product does. Next.js can't read the Python, so it is checked here."""

import re
from pathlib import Path

from utils.guards import MAX_ACCOUNT_HOLDINGS, MAX_EXPOSURE_HOLDINGS

_ROOT = Path(__file__).resolve().parent.parent
WEB = _ROOT / "unstructured-alpha-web"
PAGE = (WEB / "app" / "Landing.tsx").read_text(encoding="utf-8")
LAB = (WEB / "app" / "CrashLab.tsx").read_text(encoding="utf-8")
APP = (_ROOT / "app.py").read_text(encoding="utf-8")
NEXT = (WEB / "next.config.ts").read_text(encoding="utf-8")


def test_every_link_goes_somewhere_that_exists():
    for path in re.findall(r'href="(/[a-z]+)"', PAGE):
        assert f'source: "{path}"' in NEXT, path
    for path in set(re.findall(r'appUrl\("/([a-z-]+)"', PAGE)) | set(re.findall(r"\{APP_URL\}/([a-z-]+)", PAGE + LAB)):
        assert f'url_path="{path}"' in APP, path


def test_the_plan_limits_are_the_apps():
    from utils.report_ui import FREE_MAX_HOLDINGS
    assert f"Up to {MAX_EXPOSURE_HOLDINGS} holdings in the exposure report, instead of {FREE_MAX_HOLDINGS}" in PAGE
    assert f"Your whole account, up to {MAX_ACCOUNT_HOLDINGS} holdings" in PAGE
    desk = (_ROOT / "pages" / "75_Desk.py").read_text(encoding="utf-8")
    assert "crash_orders = crash_orders[:1]" in desk and "FREE_ACTIONS = 2" in desk
    assert "The first repair trade" in PAGE and "The top two of the other checks" in PAGE


def test_a_visitors_mix_is_carried_into_the_app():
    desk = (_ROOT / "pages" / "75_Desk.py").read_text(encoding="utf-8")
    assert "/desk?h=${encodeURIComponent(share)}&amount=${amount}" in LAB
    assert "query_params.get(ui.HOLDINGS_PARAM" in desk and 'query_params.get("amount")' in desk
