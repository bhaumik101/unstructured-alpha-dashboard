"""The watchdog must diagnose correctly, not just fail loudly.

Its first scheduled run in production exited 1 with three "unreadable" tables and
announced that a pipeline had stopped writing. Nothing had stopped writing:
DATABASE_URL was never set on the new Render service, so utils.db fell back to
SQLite and the Postgres-only ::timestamptz cast became a syntax error.

Exiting non-zero was right. The explanation was wrong, and a monitor that
misattributes its own misconfiguration to your data pipeline is how alerts get
ignored. These tests pin the distinction: configuration failure, stale table, and
unreadable table are three different findings that all still fail.
"""

from __future__ import annotations

import builtins
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

DASHBOARD = Path(__file__).resolve().parent.parent
if str(DASHBOARD) not in sys.path:
    sys.path.insert(0, str(DASHBOARD))

from cron import check_data_freshness as watchdog  # noqa: E402

_REAL_LIBRARY_SHARE = watchdog._library_share


class _FakeConn:
    def __init__(self, result):
        self._result = result

    def execute(self, _stmt):
        if isinstance(self._result, Exception):
            raise self._result
        return types.SimpleNamespace(scalar=lambda: self._result)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class _FakeEngine:
    def __init__(self, dialect: str, result=None, url: str | None = None):
        from sqlalchemy.engine import make_url

        self.dialect = types.SimpleNamespace(name=dialect)
        self._result = result
        self.url = make_url(url or f"{dialect}://u:p@test-host:5432/testdb")

    def connect(self):
        return _FakeConn(self._result)


@pytest.fixture(autouse=True)
def _library_current(monkeypatch):
    """The fake connection answers every query with one value; coverage is its own seam."""
    monkeypatch.setattr(watchdog, "_library_share", lambda conn: 0.99)


def _install_engine(monkeypatch, engine):
    """main() does `from utils.db import engine`, so patch that module.

    db_target delegates to the real implementation rather than a stub, so these
    tests exercise the shared helper the writer also uses -- the two must format
    identically or comparing their log lines is useless.
    """
    from utils.db import db_target as real_db_target

    fake_db = types.ModuleType("utils.db")
    fake_db.engine = engine
    fake_db.db_target = real_db_target
    monkeypatch.setitem(sys.modules, "utils.db", fake_db)


def test_non_postgres_is_reported_as_configuration_not_stale_data(monkeypatch, capsys):
    """The exact production failure: SQLite fallback from a missing DATABASE_URL."""
    _install_engine(monkeypatch, _FakeEngine("sqlite"))

    exit_code = watchdog.main()
    out = capsys.readouterr().out

    assert exit_code == 1, "a watchdog that cannot reach the database must still fail"
    assert "CONFIG" in out
    assert "DATABASE_URL" in out
    assert "not a data problem" in out
    # The bug being pinned: it must NOT blame the pipelines for its own config.
    assert "stopped advancing" not in out
    assert "serving old data" not in out


def test_fresh_postgres_data_passes(monkeypatch, capsys):
    fresh = datetime.now(timezone.utc)
    _install_engine(monkeypatch, _FakeEngine("postgresql", result=fresh))

    exit_code = watchdog.main()
    out = capsys.readouterr().out

    assert exit_code == 0
    assert "PASS" in out


def test_stale_table_fails_and_names_the_writer_as_behind(monkeypatch, capsys):
    ancient = datetime.now(timezone.utc) - timedelta(days=99)
    _install_engine(monkeypatch, _FakeEngine("postgresql", result=ancient))

    exit_code = watchdog.main()
    out = capsys.readouterr().out

    assert exit_code == 1
    assert "STALE" in out
    assert "stopped advancing" in out


def test_unreadable_table_is_not_described_as_a_stalled_writer(monkeypatch, capsys):
    """An unreadable table has other causes; don't assert one we haven't shown."""
    _install_engine(
        monkeypatch, _FakeEngine("postgresql", result=RuntimeError("permission denied"))
    )

    exit_code = watchdog.main()
    out = capsys.readouterr().out

    assert exit_code == 1
    assert "unreadable" in out
    assert "cause not established" in out
    assert "stopped advancing" not in out


def test_thresholds_are_not_silently_loosened():
    """Guard the numbers themselves — the fix for a false alarm must never be
    to widen the window until the alarm stops."""
    assert watchdog.CHECKS["signal_snapshots"][1] == 2
    assert watchdog.CHECKS["stock_measurements"][1] == 9
    assert watchdog.CHECKS["analytics_events"][1] == 3
    assert watchdog.LIBRARY_FRESH_DAYS == 16 and watchdog.LIBRARY_MIN_SHARE >= 0.9


def test_no_check_waits_on_a_retired_writer():
    """A check whose writer is switched off can only fail; it fired every morning
    from November 2026 on score_snapshots and macro_narratives, hiding real outages."""
    from utils.retired_jobs import RETIRED
    for table, (_col, _age, writer, _why) in watchdog.CHECKS.items():
        assert writer not in RETIRED, f"{table} waits on {writer}, which is retired"
    for table, writer in watchdog.RETIRED_CHECKS.items():
        assert writer in RETIRED and table not in watchdog.CHECKS, table


def test_retired_tables_are_named_as_skipped_not_silently_dropped(monkeypatch, capsys):
    _install_engine(monkeypatch, _FakeEngine("postgresql", result=datetime.now(timezone.utc)))
    assert watchdog.main() == 0
    out = capsys.readouterr().out
    for table in watchdog.RETIRED_CHECKS:
        assert f"SKIP    {table}" in out
    assert "library coverage" in out and "99%" in out


def test_a_library_run_that_measured_too_little_fails(monkeypatch, capsys):
    """Fresh newest row, but most stocks weeks old: the run died part-way."""
    monkeypatch.setattr(watchdog, "_library_share", lambda conn: 0.40)
    _install_engine(monkeypatch, _FakeEngine("postgresql", result=datetime.now(timezone.utc)))
    assert watchdog.main() == 1
    out = capsys.readouterr().out
    assert "STALE" in out and "40% measured within 16d" in out and "re-measured too little" in out


def test_unreadable_coverage_is_not_a_pass(monkeypatch, capsys):
    def boom(conn):
        raise RuntimeError("no such table")
    monkeypatch.setattr(watchdog, "_library_share", boom)
    _install_engine(monkeypatch, _FakeEngine("postgresql", result=datetime.now(timezone.utc)))
    assert watchdog.main() == 1
    assert "stock library coverage: unreadable" in capsys.readouterr().out


def test_the_coverage_query_counts_only_the_active_library():
    import inspect
    src = inspect.getsource(_REAL_LIBRARY_SHARE)
    assert "GROUP BY ticker" in src and ":active" in src and ":fresh" in src


def test_db_target_never_leaks_credentials():
    """The whole point is that this string is safe to print in a build log.

    Tests the shared helper directly, since both the scorer and the watchdog
    print it and a leak in either would put credentials in Render's logs.
    """
    from sqlalchemy.engine import make_url

    from utils.db import db_target

    class _E:
        url = make_url("postgresql://user:sup3rsecret@db.example.com:5432/appdb")

    target = db_target(_E())
    assert target == "db.example.com:5432/appdb"
    assert "sup3rsecret" not in target
    assert "user" not in target


def test_db_target_is_printed_next_to_the_verdict(monkeypatch, capsys):
    """score-core reported written=538 while the app's table sat ten days stale.
    Two services, two databases, no way to see it. Print what we read."""
    from sqlalchemy.engine import make_url

    engine = _FakeEngine("postgresql", result=datetime.now(timezone.utc))
    engine.url = make_url("postgresql://u:p@prod-host:5432/unstructured")
    _install_engine(monkeypatch, engine)

    watchdog.main()
    out = capsys.readouterr().out
    assert "db=prod-host:5432/unstructured" in out


def test_db_target_never_raises_into_its_caller():
    """A diagnostic must not be able to take down the check it annotates.

    The first version read engine.url outside the try block, so an engine
    without a url attribute raised straight through -- turning a freshness
    check into a crash for the sake of a log line.
    """
    from utils.db import db_target

    class _Broken:
        @property
        def url(self):
            raise RuntimeError("no url here")

    assert db_target(_Broken()) == "unknown"
    assert db_target(object()) == "unknown"


def test_db_target_makes_the_sqlite_fallback_obvious():
    """The SQLite fallback IS the misconfiguration, so name it, don't render it
    as '?/path' which reads like the parser gave up."""
    from sqlalchemy.engine import make_url

    from utils.db import db_target

    class _E:
        url = make_url("sqlite:////Users/someone/.unstructured_alpha/app.db")

    target = db_target(_E())
    assert target.startswith("sqlite:")
    assert "?" not in target


def test_the_weekly_job_s_outputs_are_watched():
    """The weekly-universe job's first live run stalled in the track-record
    step for hours with nothing flagging it. Both of its outputs are watched,
    and the track record's limit leaves room for one monthly rerun plus one
    missed week -- no more."""
    from cron import track_record

    assert watchdog.CHECKS["stock_measurements"][:2] == ("measured_at", 9)
    column, limit, writer, _ = watchdog.CHECKS["research_results"]
    assert column == "computed_at"
    assert track_record.RERUN_DAYS + 7 <= limit <= track_record.RERUN_DAYS + 14
    assert writer == "track_record"
