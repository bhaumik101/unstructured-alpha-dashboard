"""The Sunday summary carries the reader's referral link: a friend gets 14 days instead of 7."""
from urllib.parse import parse_qs, urlparse

from utils import exposure_email as xe
from utils import referral


def test_the_link_is_on_the_email_host_never_localhost():
    url = referral.link_for("AB12CD34", "https://app.unstructuredalpha.com/")
    u = urlparse(url)
    assert (u.scheme, u.netloc, u.path) == ("https", "app.unstructuredalpha.com", "/upgrade-to-pro")
    q = parse_qs(u.query)
    assert q["ref"] == ["AB12CD34"] and q["utm_campaign"] == ["referral"]


def test_the_free_month_is_promised_only_to_pro_readers():
    pro = xe.referral_html("AB12CD34", True, "https://app.example")
    free = xe.referral_html("AB12CD34", False, "https://app.example")
    for box in (pro, free):
        assert "14-day free trial of Investor Pro instead of 7" in box
        assert 'href="https://app.example/upgrade-to-pro?ref=AB12CD34&amp;utm_source=weekly_email' in box
    assert "Your link: <a" in free and ">app.example/upgrade-to-pro?ref=AB12CD34</a>" in free
    assert "your next month of Investor Pro is free" in pro
    assert "free month" not in free.lower() and "next month" not in free
    assert xe.referral_html("", True) == ""


def test_the_box_sits_after_the_report_button():
    body = xe.build_weekly_email("P", {"portfolio": {"readings": {}}},
                                 referral=xe.referral_html("AB12CD34", False, "https://app.example"))["html"]
    assert body.index("Open the full report") < body.index("Know someone who would use this?") < body.index(
        "You receive this because")


def test_the_job_builds_it_per_person_and_survives_a_failure(monkeypatch):
    from cron import send_exposure_weekly as job
    monkeypatch.setattr(referral, "get_or_create_referral_code", lambda uid: f"CODE{uid}")
    monkeypatch.setattr(job, "APP_BASE", "https://the-job-host.example")
    box = job._referral(7, True)
    assert "https://the-job-host.example/upgrade-to-pro?ref=CODE7" in box and "next month" in box
    monkeypatch.setattr(referral, "get_or_create_referral_code",
                        lambda uid: (_ for _ in ()).throw(RuntimeError("db down")))
    assert job._referral(7, True) == ""
    src = open(job.__file__).read()
    assert 'referral=_referral(uid, str(person.get("subscription_tier")) == "pro")' in src


def test_a_referred_signup_records_the_code_from_the_link():
    # The link lands on Upgrade with ?ref=; both sign-up forms read it from the URL.
    import pathlib
    ui = (pathlib.Path(referral.__file__).parent / "auth_ui.py").read_text()
    assert '_ref = st.query_params.get("ref", "")' in ui and "signup(email, password, ref_code=_ref)" in ui
