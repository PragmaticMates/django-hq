"""Each module's collector and its three contributions: tiles, panel, JSON."""

from datetime import UTC, datetime, timedelta

import pytest
from django.db import DatabaseError
from django.test import override_settings

from hq.modules.environment.facts import environment_variables
from hq.modules.environment.module import EnvironmentModule
from hq.modules.migrations.facts import pending_migrations
from hq.modules.migrations.module import MigrationsModule
from hq.modules.release import buildinfo
from hq.modules.release import facts as release_facts_module
from hq.modules.release.module import ReleaseModule
from hq.modules.runtime import facts as runtime_facts_module
from hq.modules.runtime.module import RuntimeModule
from hq.modules.settings.facts import django_settings
from hq.modules.settings.module import SettingsModule
from hq.modules.storage.facts import database_size, directory_size, storage_facts
from hq.modules.storage.module import StorageModule

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clear_buildinfo():
    buildinfo.reset()
    yield
    buildinfo.reset()


# --------------------------------------------------------------------------- release


class TestReleaseTimestamps:
    """The naive/aware mismatch that would otherwise be a hard 500."""

    @override_settings(USE_TZ=True)
    def test_naive_becomes_aware_when_use_tz(self):
        assert release_facts_module._comparable(datetime(2026, 8, 11, 2, 30)).tzinfo is not None

    @override_settings(USE_TZ=False)
    def test_aware_becomes_naive_when_not_use_tz(self):
        assert release_facts_module._comparable(datetime(2026, 8, 11, 2, 30, tzinfo=UTC)).tzinfo is None

    def test_none_passes_through(self):
        assert release_facts_module._comparable(None) is None


class TestPipelineStages:
    def test_proportional_segments(self):
        committed = datetime(2026, 8, 11, 2, 0, tzinfo=UTC)
        stages = release_facts_module.pipeline_stages(
            committed, committed + timedelta(minutes=5), committed + timedelta(minutes=8)
        )
        assert [stage["seconds"] for stage in stages["stages"]] == [300, 180]
        assert stages["total_seconds"] == 480

    def test_clocks_disagreeing_yields_nothing(self):
        """A bar drawn from a negative span would be fiction."""
        now = datetime(2026, 8, 11, 2, 0, tzinfo=UTC)
        assert release_facts_module.pipeline_stages(now, now - timedelta(minutes=5), now) is None

    @pytest.mark.parametrize("missing", [0, 1, 2])
    def test_any_missing_timestamp_yields_nothing(self, missing):
        args = [datetime(2026, 8, 11, 2, 0, tzinfo=UTC)] * 3
        args[missing] = None
        assert release_facts_module.pipeline_stages(*args) is None


class TestSentryOptional:
    def test_absent_sdk_is_not_an_error(self, monkeypatch):
        monkeypatch.setattr(release_facts_module, "sentry_sdk", None)
        assert release_facts_module.sentry_release_in_use() is None

    @pytest.mark.parametrize(("active", "expected"), [(False, None), (True, "portfolio@v1")])
    def test_release_reported_only_while_reporting(self, monkeypatch, active, expected):
        class Client:
            options = {"release": "portfolio@v1"}

            def is_active(self):
                return active

        monkeypatch.setattr(
            release_facts_module, "sentry_sdk", type("SDK", (), {"get_client": staticmethod(lambda: Client())})
        )
        assert release_facts_module.sentry_release_in_use() == expected


class TestReleaseModule:
    @override_settings(HQ={"RELEASE": {"REPO_URL": "https://github.com/acme/widget"}})
    def test_provider_detected_without_being_configured(self, monkeypatch, tmp_path):
        (tmp_path / "build-hash").write_text("9e9cf9c1234567890")
        monkeypatch.setenv("HQ_BUILD_DIR", str(tmp_path))
        buildinfo.reset()

        facts = release_facts_module.release_facts()

        assert facts["provider"] == "github"
        assert facts["commit_url"].endswith("/commit/9e9cf9c1234567890")
        assert facts["repo_name"] == "acme/widget"

    def test_tiles_and_json_survive_nothing_being_configured(self, rf):
        module = ReleaseModule()
        assert len(module.get_tiles(rf.get("/"))) == 5
        assert module.get_json(rf.get("/"))["version"] is None

    def test_panel_names_its_template(self, rf):
        assert ReleaseModule().get_panel(rf.get("/"))["template"] == "hq/panels/release.html"


# --------------------------------------------------------------------------- runtime


class TestRuntime:
    def test_sqlite_reports_its_version(self):
        """The suite runs on SQLite; a PostgreSQL-only query would drop the row here."""
        entry = runtime_facts_module.database_version()
        assert entry["key"] == "sqlite"
        assert entry["value"]

    def test_unknown_vendor_drops_the_row(self, monkeypatch):
        monkeypatch.setattr(runtime_facts_module.connection, "vendor", "oracle")
        assert runtime_facts_module.database_version() is None

    def test_dead_connection_drops_the_row_rather_than_the_page(self, monkeypatch):
        monkeypatch.setattr(runtime_facts_module.connection, "vendor", "postgresql")

        def explode():
            raise DatabaseError("connection refused")

        monkeypatch.setattr(runtime_facts_module.connection, "cursor", explode)
        assert runtime_facts_module.database_version() is None

    def test_json_keys_off_key_not_label(self, rf):
        payload = RuntimeModule().get_json(rf.get("/"))
        assert "python" in payload["versions"]
        assert "django" in payload["versions"]

    def test_module_is_half_width(self):
        """It pairs with migrations; a full-width strip left two thirds of the row empty."""
        assert RuntimeModule().width == "half"


# --------------------------------------------------------------------------- migrations


class TestMigrations:
    def test_nothing_pending_is_an_empty_list(self, rf):
        assert pending_migrations(rf.get("/")) == []

    def test_json_is_a_list_not_a_count(self, rf):
        assert MigrationsModule().get_json(rf.get("/")) == {"pending": []}

    def test_module_is_half_width(self):
        assert MigrationsModule().width == "half"


# --------------------------------------------------------------------------- storage


class TestStorage:
    def test_directory_size_sums_files(self, tmp_path):
        (tmp_path / "a").write_bytes(b"x" * 100)
        (tmp_path / "sub").mkdir()
        (tmp_path / "sub" / "b").write_bytes(b"y" * 50)
        assert directory_size(tmp_path) == 150

    def test_missing_path_is_none(self, tmp_path):
        assert directory_size(tmp_path / "nope") is None
        assert directory_size(None) is None

    def test_budget_stops_the_walk(self, tmp_path):
        """Past the budget it declines to answer rather than holding a worker."""
        for index in range(10):
            (tmp_path / str(index)).write_bytes(b"x")
        assert directory_size(tmp_path, budget=5) is None
        assert directory_size(tmp_path, budget=100) == 10

    def test_database_size_is_none_off_postgresql(self):
        """pg_database_size() has no equivalent worth guessing at."""
        assert database_size() is None

    def test_survives_no_media_root(self):
        facts = storage_facts()
        assert facts["disk_total"] is None
        assert facts["disk_chart"] is None

    @override_settings(HQ={"STORAGE": {"MEASURE_DIRECTORY": False}})
    def test_measurement_can_be_switched_off(self):
        assert storage_facts()["media_measured"] is False

    def test_json_carries_units_in_the_keys(self, rf):
        payload = StorageModule().get_json(rf.get("/"))
        assert set(payload) == {"disk_total_mb", "disk_used_mb", "disk_free_mb", "database_mb", "media_mb"}

    def test_panel_context_is_nested_under_storage(self, rf):
        """The template reads `storage.disk_chart`, and a missing key in a Django template is
        silently falsy -- flattening this would render an empty panel rather than raising."""
        context = StorageModule().get_panel(rf.get("/"))["context"]
        assert set(context) == {"storage"}
        assert "disk_chart" in context["storage"]


# --------------------------------------------------------------------------- the two dumps


class TestDumps:
    def test_secrets_are_never_shown(self, monkeypatch, rf):
        monkeypatch.setenv("MY_API_TOKEN", "super-secret-value")
        entries = {entry["name"]: entry for entry in environment_variables(rf.get("/"))}
        assert entries["MY_API_TOKEN"]["hidden"] is True
        assert "value" not in entries["MY_API_TOKEN"]
        assert entries["MY_API_TOKEN"]["fingerprint"]

    def test_ordinary_variables_are_shown(self, monkeypatch, rf):
        monkeypatch.setenv("MY_PLAIN_SETTING", "visible")
        entries = {entry["name"]: entry for entry in environment_variables(rf.get("/"))}
        assert entries["MY_PLAIN_SETTING"]["value"] == "visible"

    def test_secret_key_is_cleansed_in_settings(self, rf):
        entries = {entry["name"]: entry for entry in django_settings(rf.get("/"))}
        assert entries["SECRET_KEY"]["hidden"] is True
        assert entries["SECRET_KEY"]["fingerprint"]

    def test_both_share_one_panel_template(self, rf):
        """One disclosure list answering the same question of two sources."""
        assert EnvironmentModule().get_panel(rf.get("/"))["template"] == "hq/panels/secret_list.html"
        assert SettingsModule().get_panel(rf.get("/"))["template"] == "hq/panels/secret_list.html"

    def test_slugs_avoid_the_reserved_console_key(self):
        """`environment` is the console's own JSON key -- the registry would reject it."""
        assert EnvironmentModule().slug == "environment_variables"
        assert SettingsModule().slug == "django_settings"
