"""The collectors, including every degradation the page is supposed to survive."""

from datetime import datetime, timedelta, timezone

import pytest
from django.db import DatabaseError
from django.test import override_settings

from hq.modules.status import facts

pytestmark = pytest.mark.django_db


class TestFormatDuration:
    @pytest.mark.parametrize(
        ("seconds", "expected"),
        [
            (0, "0 s"),
            (42, "42 s"),
            (60, "1 min"),
            (1122, "18 min 42 s"),
            (7200, "2 h"),  # exact -- never "2 h 0 min", and never "2 h 5 s"
            (7500, "2 h 5 min"),
            (86400, "1 d"),
            (277200, "3 d 5 h"),
            (-5, "0 s"),  # a clock that ran backwards is not a negative duration
        ],
    )
    def test_two_adjacent_units(self, seconds, expected):
        assert facts.format_duration(seconds) == expected


class TestFormatBytes:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [(0, "0 B"), (512, "512 B"), (1024, "1.0 kB"), (1536, "1.5 kB"), (1024**3, "1.0 GB"), (1024**5, "1024.0 TB")],
    )
    def test_largest_readable_unit(self, value, expected):
        assert facts.format_bytes(value) == expected


class TestDonut:
    def test_geometry_sums_to_the_circumference(self):
        chart = facts.donut([("Used", 25, "used"), ("Free", 75, "free")])
        lengths = [float(entry["dash"].split()[0]) for entry in chart["slices"]]
        assert sum(lengths) == pytest.approx(chart["circumference"], rel=1e-6)

    def test_percentages(self):
        chart = facts.donut([("Used", 25, "used"), ("Free", 75, "free")])
        assert [entry["percent"] for entry in chart["slices"]] == [25.0, 75.0]

    def test_offsets_are_cumulative_and_negative(self):
        chart = facts.donut([("A", 1, "a"), ("B", 1, "b")])
        assert float(chart["slices"][0]["offset"]) == 0
        assert float(chart["slices"][1]["offset"]) < 0

    def test_all_zero_does_not_divide_by_zero(self):
        """An empty database and an empty media root is a real state, not an error."""
        chart = facts.donut([("Database", 0, "database"), ("Media", 0, "media")])
        assert [entry["percent"] for entry in chart["slices"]] == [0, 0]
        assert chart["total_text"] == "0 B"


class TestPipelineStages:
    def test_proportional_segments(self):
        committed = datetime(2026, 8, 11, 2, 0, tzinfo=timezone.utc)
        stages = facts.pipeline_stages(committed, committed + timedelta(minutes=5), committed + timedelta(minutes=8))
        assert [stage["seconds"] for stage in stages["stages"]] == [300, 180]
        assert stages["total_seconds"] == 480

    def test_clocks_disagreeing_yields_nothing(self):
        """A bar drawn from a negative span would be fiction."""
        now = datetime(2026, 8, 11, 2, 0, tzinfo=timezone.utc)
        assert facts.pipeline_stages(now, now - timedelta(minutes=5), now) is None

    @pytest.mark.parametrize("missing", [0, 1, 2])
    def test_any_missing_timestamp_yields_nothing(self, missing):
        args = [datetime(2026, 8, 11, 2, 0, tzinfo=timezone.utc)] * 3
        args[missing] = None
        assert facts.pipeline_stages(*args) is None


class TestComparable:
    """The naive/aware mismatch that would otherwise be a hard 500."""

    @override_settings(USE_TZ=True)
    def test_naive_becomes_aware_when_use_tz(self):
        result = facts._comparable(datetime(2026, 8, 11, 2, 30))
        assert result.tzinfo is not None

    @override_settings(USE_TZ=False)
    def test_aware_becomes_naive_when_not_use_tz(self):
        result = facts._comparable(datetime(2026, 8, 11, 2, 30, tzinfo=timezone.utc))
        assert result.tzinfo is None

    def test_none_passes_through(self):
        assert facts._comparable(None) is None

    @override_settings(USE_TZ=True)
    def test_uptime_survives_a_naive_build_timestamp(self, monkeypatch, tmp_path):
        """The end-to-end version: a pipeline writing offset-less dates must not 500."""
        (tmp_path / "build-timestamp").write_text("2026-08-11T02:30:00")
        monkeypatch.setenv("HQ_BUILD_DIR", str(tmp_path))
        monkeypatch.setenv("DEPLOYMENT_TIMESTAMP", "2026-08-11T02:31:00")
        from hq.modules.status import buildinfo

        buildinfo.reset()

        result = facts.status_facts()

        assert result["uptime_seconds"] is not None
        assert result["uptime"]


class TestDatabasePortability:
    def test_sqlite_reports_its_version(self):
        """The suite runs on SQLite; a PostgreSQL-only query would drop the row here."""
        entry = facts.database_version()
        assert entry is not None
        assert entry["key"] == "sqlite"
        assert entry["value"]

    def test_database_size_is_none_off_postgresql(self):
        """pg_database_size() has no equivalent worth guessing at."""
        assert facts.database_size() is None

    def test_unknown_vendor_drops_the_row(self, monkeypatch):
        monkeypatch.setattr(facts.connection, "vendor", "oracle")
        assert facts.database_version() is None

    def test_dead_connection_drops_the_row_rather_than_the_page(self, monkeypatch):
        monkeypatch.setattr(facts.connection, "vendor", "postgresql")

        def explode():
            raise DatabaseError("connection refused")

        monkeypatch.setattr(facts.connection, "cursor", explode)
        assert facts.database_version() is None
        assert facts.database_size() is None


class TestDirectorySize:
    def test_sums_files(self, tmp_path):
        (tmp_path / "a").write_bytes(b"x" * 100)
        (tmp_path / "sub").mkdir()
        (tmp_path / "sub" / "b").write_bytes(b"y" * 50)
        assert facts.directory_size(tmp_path) == 150

    def test_missing_path_is_none(self, tmp_path):
        assert facts.directory_size(tmp_path / "nope") is None
        assert facts.directory_size(None) is None

    def test_budget_stops_the_walk(self, tmp_path):
        """Past the budget it declines to answer rather than holding a worker."""
        for index in range(10):
            (tmp_path / str(index)).write_bytes(b"x")
        assert facts.directory_size(tmp_path, budget=5) is None
        assert facts.directory_size(tmp_path, budget=100) == 10


class TestFingerprint:
    def test_stable_for_the_same_input(self):
        assert facts.fingerprint("SECRET_KEY", "abc") == facts.fingerprint("SECRET_KEY", "abc")

    def test_salted_by_name(self):
        """Two variables holding the same value must not reveal that by matching."""
        assert facts.fingerprint("A_TOKEN", "same") != facts.fingerprint("B_TOKEN", "same")

    def test_eight_hex_characters(self):
        value = facts.fingerprint("SECRET_KEY", "abc")
        assert len(value) == 8
        assert all(character in "0123456789abcdef" for character in value)

    def test_unset_is_none(self):
        assert facts.fingerprint("SECRET_KEY", "") is None
        assert facts.fingerprint("SECRET_KEY", None) is None

    def test_keyed_off_secret_key(self):
        """Not a bare digest: an attacker who guesses the input still cannot reproduce it."""
        before = facts.fingerprint("SECRET_KEY", "abc")
        with override_settings(SECRET_KEY="a-different-secret"):
            assert facts.fingerprint("SECRET_KEY", "abc") != before


class TestRedaction:
    def test_secrets_are_never_shown(self, monkeypatch):
        monkeypatch.setenv("MY_API_TOKEN", "super-secret-value")
        entries = {entry["name"]: entry for entry in facts.environment_variables()}
        assert entries["MY_API_TOKEN"]["hidden"] is True
        assert "value" not in entries["MY_API_TOKEN"]
        assert entries["MY_API_TOKEN"]["fingerprint"]

    def test_ordinary_variables_are_shown(self, monkeypatch):
        monkeypatch.setenv("MY_PLAIN_SETTING", "visible")
        entries = {entry["name"]: entry for entry in facts.environment_variables()}
        assert entries["MY_PLAIN_SETTING"]["value"] == "visible"

    def test_secret_key_is_cleansed_in_settings(self):
        entries = {entry["name"]: entry for entry in facts.django_settings()}
        assert entries["SECRET_KEY"]["hidden"] is True
        assert entries["SECRET_KEY"]["fingerprint"]


class TestSentryOptional:
    def test_absent_sdk_is_not_an_error(self, monkeypatch):
        monkeypatch.setattr(facts, "sentry_sdk", None)
        assert facts.sentry_release_in_use() is None

    def test_inactive_client_reports_nothing(self, monkeypatch):
        class Client:
            options = {"release": "portfolio@v1"}

            def is_active(self):
                return False

        monkeypatch.setattr(facts, "sentry_sdk", type("SDK", (), {"get_client": staticmethod(lambda: Client())}))
        assert facts.sentry_release_in_use() is None

    def test_active_client_reports_its_release(self, monkeypatch):
        class Client:
            options = {"release": "portfolio@v1"}

            def is_active(self):
                return True

        monkeypatch.setattr(facts, "sentry_sdk", type("SDK", (), {"get_client": staticmethod(lambda: Client())}))
        assert facts.sentry_release_in_use() == "portfolio@v1"


class TestEnvironment:
    @override_settings(HQ={"STATUS": {"ENVIRONMENT": "production"}})
    def test_plain_string(self):
        assert facts.environment() == "production"

    @override_settings(HQ={"STATUS": {"ENVIRONMENT": lambda: "stage"}})
    def test_callable(self):
        assert facts.environment() == "stage"

    def test_enum_is_unwrapped(self):
        import enum

        class Env(enum.Enum):
            PRODUCTION = "production"

        with override_settings(HQ={"STATUS": {"ENVIRONMENT": Env.PRODUCTION}}):
            assert facts.environment() == "production"

    def test_falls_back_to_the_projects_own_setting(self):
        with override_settings(ENVIRONMENT="development"):
            assert facts.environment() == "development"

    def test_absent_is_none(self):
        assert facts.environment() is None


class TestDumpsAreOptIn:
    def test_off_by_default(self):
        result = facts.status_facts()
        assert result["environment_variables"] is None
        assert result["django_settings"] is None

    @override_settings(HQ={"STATUS": {"SHOW_ENVIRONMENT": True, "SHOW_SETTINGS": True}})
    def test_present_when_asked_for(self):
        result = facts.status_facts()
        assert result["environment_variables"]
        assert result["django_settings"]


class TestStatusFacts:
    def test_survives_a_project_with_nothing_configured(self):
        """The library default: no repo, no Sentry, no media root, SQLite."""
        result = facts.status_facts()
        assert result["repo_url"] is None
        assert result["commit_url"] is None
        assert result["migrations"] == []
        assert result["storage"]["disk_total"] is None
        assert result["runtime"]

    @override_settings(HQ={"STATUS": {"REPO_URL": "https://github.com/acme/widget"}})
    def test_provider_detected_without_being_configured(self, monkeypatch, tmp_path):
        (tmp_path / "build-hash").write_text("9e9cf9c1234567890")
        monkeypatch.setenv("HQ_BUILD_DIR", str(tmp_path))
        from hq.modules.status import buildinfo

        buildinfo.reset()

        result = facts.status_facts()

        assert result["provider"] == "github"
        assert result["commit_url"].endswith("/commit/9e9cf9c1234567890")
        assert result["repo_name"] == "acme/widget"

    @override_settings(HQ={"STATUS": {"ENVIRONMENT": "Production Box"}})
    def test_environment_slug_is_safe_for_a_class_name(self):
        assert facts.status_facts()["environment_slug"] == "production-box"
