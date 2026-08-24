"""The one module that must keep working with no Django around it."""

import subprocess
import sys
from datetime import UTC, datetime, timedelta

import pytest

from hq.modules.release import buildinfo


@pytest.fixture(autouse=True)
def _clear_cache():
    buildinfo.reset()
    yield
    buildinfo.reset()


@pytest.fixture
def build_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("HQ_BUILD_DIR", str(tmp_path))
    buildinfo.reset()
    return tmp_path


def write(directory, name, content):
    (directory / name).write_text(content)


class TestReading:
    def test_reads_from_files(self, build_dir):
        write(build_dir, "build-hash", "9e9cf9c1234567890abcdef1234567890abcdef1\n")
        assert buildinfo.commit().startswith("9e9cf9c")
        assert buildinfo.commit_short() == "9e9cf9c"

    def test_environment_wins_over_file(self, build_dir, monkeypatch):
        write(build_dir, "build-version", "v1.0.0")
        monkeypatch.setenv("BUILD_VERSION", "v2.0.0")
        buildinfo.reset()
        assert buildinfo.version() == "v2.0.0"

    def test_file_is_the_fallback_not_a_duplicate(self, build_dir):
        """A scheduler container has the files but none of the exports."""
        write(build_dir, "build-version", "v1.0.0")
        assert buildinfo.version() == "v1.0.0"

    def test_missing_build_directory_is_all_none(self, monkeypatch):
        monkeypatch.setenv("HQ_BUILD_DIR", "/nonexistent-build-dir")
        buildinfo.reset()
        assert buildinfo.commit() is None
        assert buildinfo.version() is None
        assert buildinfo.build_number() is None

    def test_empty_file_reads_as_absent(self, build_dir):
        """`git describe` with no tag writes an empty file, which is not a version."""
        write(build_dir, "build-version", "\n")
        assert buildinfo.version() is None

    def test_custom_environment_prefix(self, build_dir, monkeypatch):
        monkeypatch.setenv("HQ_BUILD_ENV_PREFIX", "CI_")
        monkeypatch.setenv("CI_BRANCH", "release")
        buildinfo.reset()
        assert buildinfo.build_info()["branch"] == "release"


class TestCommitsSinceTag:
    @pytest.mark.parametrize(("written", "expected"), [("0", 0), ("12", 12), ("", None), ("garbage", None)])
    def test_parsing(self, build_dir, written, expected):
        write(build_dir, "build-ahead", written)
        assert buildinfo.commits_since_tag() == expected

    def test_zero_means_on_the_tag_not_unknown(self, build_dir):
        """0 and None are different answers and must not collapse into each other."""
        write(build_dir, "build-ahead", "0")
        assert buildinfo.commits_since_tag() == 0
        assert buildinfo.commits_since_tag() is not None


class TestTimestampParsing:
    """The shapes a real pipeline actually writes."""

    @pytest.mark.parametrize(
        ("written", "expected"),
        [
            # `date -u +%Y-%m-%dT%H:%M:%S%z` -- no colon in the offset.
            ("2026-08-11T02:30:00+0000", datetime(2026, 8, 11, 2, 30, tzinfo=UTC)),
            ("2026-08-11T04:30:00+0200", datetime(2026, 8, 11, 2, 30, tzinfo=UTC)),
            # Already normalised.
            ("2026-08-11T02:30:00+00:00", datetime(2026, 8, 11, 2, 30, tzinfo=UTC)),
            # A Zulu suffix, which `git log --format=%cI` never writes but plenty of tools do.
            ("2026-08-11T02:30:00Z", datetime(2026, 8, 11, 2, 30, tzinfo=UTC)),
        ],
    )
    def test_offsets(self, written, expected):
        assert buildinfo._parsed(written) == expected

    def test_naive_stays_naive(self):
        """Reconciling with USE_TZ is facts.py's job -- this module has no Django to ask."""
        parsed = buildinfo._parsed("2026-08-11T02:30:00")
        assert parsed is not None
        assert parsed.tzinfo is None

    @pytest.mark.parametrize("written", ["", None, "not a date", "2026-13-45"])
    def test_unparseable_is_none(self, written):
        assert buildinfo._parsed(written) is None

    def test_offset_regex_does_not_eat_a_date(self):
        """The offset pattern is anchored, so a bare date is not mangled into one."""
        assert buildinfo._parsed("2026-08-11") == datetime(2026, 8, 11)


class TestSentryRelease:
    def test_carries_version_and_commit(self, build_dir):
        write(build_dir, "build-version", "v1.2.0")
        write(build_dir, "build-hash", "9e9cf9c1234567890")
        assert buildinfo.sentry_release("portfolio") == "portfolio@v1.2.0+9e9cf9c"

    def test_commit_alone_is_enough(self, build_dir):
        write(build_dir, "build-hash", "9e9cf9c1234567890")
        assert buildinfo.sentry_release("portfolio") == "portfolio@9e9cf9c"

    def test_nothing_known_is_none(self, build_dir):
        """Better unset than a bare package name lumping every deploy into one release."""
        assert buildinfo.sentry_release("portfolio") is None


class TestContainerId:
    def test_none_outside_docker(self, monkeypatch):
        monkeypatch.setattr(buildinfo.Path, "exists", lambda self: False)
        buildinfo.reset()
        assert buildinfo.container_id() is None


class TestImportInvariant:
    def test_importing_buildinfo_does_not_import_django(self):
        """The regression guard for the constraint the whole module is shaped by.

        A host project imports this from its *settings* module to label an admin header or a
        Sentry release, and at that moment ``django.conf.settings`` is still being built. A
        subprocess, because by the time this test runs Django is long since imported here.
        """
        code = (
            "import sys; import hq.modules.release.buildinfo as b; "
            "leaked = sorted(m for m in sys.modules if m == 'django' or m.startswith('django.')); "
            "print(leaked); sys.exit(1 if leaked else 0)"
        )
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
        assert result.returncode == 0, f"buildinfo dragged Django in: {result.stdout.strip()}"


class TestBuildInfoDict:
    def test_shape(self, build_dir, monkeypatch):
        write(build_dir, "build-hash", "9e9cf9c1234567890")
        write(build_dir, "build-subject", "Fix the thing")
        write(build_dir, "build-branch", "main")
        write(build_dir, "build-commit-date", "2026-08-11T02:30:00+0000")
        monkeypatch.setenv("DEPLOYMENT_TIMESTAMP", "2026-08-11T02:40:00+0000")
        buildinfo.reset()

        facts = buildinfo.build_info()

        assert facts["commit_short"] == "9e9cf9c"
        assert facts["subject"] == "Fix the thing"
        assert facts["branch"] == "main"
        assert facts["deployed_at"] - facts["committed_at"] == timedelta(minutes=10)
        # URLs are links.py's job -- this module cannot know which forge the code is on.
        assert "commit_url" not in facts


class TestTimestampSanity:
    """A timestamp in the wrong shape is indistinguishable from a missing one, so it is reported."""

    @pytest.fixture(autouse=True)
    def _no_ambient_deployment(self, monkeypatch):
        """A container running the suite has one of its own, and every case here would see it."""
        monkeypatch.delenv("DEPLOYMENT_TIMESTAMP", raising=False)

    def test_nothing_set_is_nothing_broken(self, build_dir):
        assert buildinfo.unparseable_timestamps() == []

    def test_a_well_formed_timestamp_is_not_reported(self, build_dir, monkeypatch):
        monkeypatch.setenv("BUILD_TIMESTAMP", "2026-08-24T08:16:58+0000")
        monkeypatch.setenv("DEPLOYMENT_TIMESTAMP", "2026-08-24T10:25:37+0200")
        assert buildinfo.unparseable_timestamps() == []

    def test_a_compact_stamp_is_reported(self, build_dir, monkeypatch):
        """`date +%Y%m%d%H%M%S` is the shape that actually gets written by mistake."""
        monkeypatch.setenv("DEPLOYMENT_TIMESTAMP", "20260813150849")
        assert buildinfo.unparseable_timestamps() == ["DEPLOYMENT_TIMESTAMP"]

    def test_every_broken_one_is_named(self, build_dir, monkeypatch):
        monkeypatch.setenv("BUILD_TIMESTAMP", "not a date")
        monkeypatch.setenv("BUILD_COMMIT_DATE", "yesterday")
        monkeypatch.setenv("DEPLOYMENT_TIMESTAMP", "20260813150849")
        assert buildinfo.unparseable_timestamps() == [
            "BUILD_TIMESTAMP",
            "BUILD_COMMIT_DATE",
            "DEPLOYMENT_TIMESTAMP",
        ]

    def test_a_broken_file_counts_too(self, build_dir):
        """The scheduler container has the files and none of the exports, and must still be told."""
        write(build_dir, "build-timestamp", "20260813150849")
        assert buildinfo.unparseable_timestamps() == ["BUILD_TIMESTAMP"]

    def test_the_custom_prefix_is_used_in_the_names(self, build_dir, monkeypatch):
        monkeypatch.setenv("HQ_BUILD_ENV_PREFIX", "IMAGE_")
        monkeypatch.setenv("IMAGE_TIMESTAMP", "not a date")
        assert buildinfo.unparseable_timestamps() == ["IMAGE_TIMESTAMP"]
