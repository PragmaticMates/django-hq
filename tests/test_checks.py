"""The startup checks, which exist so a misconfiguration is loud rather than a blank panel."""

import pytest

from hq.apps import check_configuration
from hq.modules.release import buildinfo


@pytest.fixture(autouse=True)
def _clean_environment(tmp_path, monkeypatch):
    """No build facts and no ambient deploy stamp, so each case sets only what it is about."""
    monkeypatch.setenv("HQ_BUILD_DIR", str(tmp_path))
    monkeypatch.delenv("DEPLOYMENT_TIMESTAMP", raising=False)
    buildinfo.reset()
    yield
    buildinfo.reset()


def ids(errors):
    return [error.id for error in errors]


def test_a_sane_configuration_reports_nothing():
    assert check_configuration(None) == []


def test_an_unparseable_timestamp_is_reported(monkeypatch):
    monkeypatch.setenv("DEPLOYMENT_TIMESTAMP", "20260813150849")

    warnings = [error for error in check_configuration(None) if error.id == "hq.W003"]

    assert len(warnings) == 1
    assert "DEPLOYMENT_TIMESTAMP" in warnings[0].msg


def test_a_well_formed_timestamp_is_not_reported(monkeypatch):
    monkeypatch.setenv("DEPLOYMENT_TIMESTAMP", "2026-08-24T10:25:37+0200")

    assert "hq.W003" not in ids(check_configuration(None))
