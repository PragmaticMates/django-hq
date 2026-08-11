"""The console as a person and as a script meet it."""

import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.utils.translation import override as override_language

pytestmark = pytest.mark.django_db

CONSOLE = "/console/"
JSON = "/console/json/"

ALL_MODULES = [
    "hq.modules.release.module.ReleaseModule",
    "hq.modules.runtime.module.RuntimeModule",
    "hq.modules.migrations.module.MigrationsModule",
    "hq.modules.storage.module.StorageModule",
    "hq.modules.environment.module.EnvironmentModule",
    "hq.modules.settings.module.SettingsModule",
]


@pytest.fixture
def superuser(db):
    return get_user_model().objects.create_superuser(username="root", email="root@example.com", password="x")


@pytest.fixture
def ordinary(db):
    return get_user_model().objects.create_user(username="plain", email="plain@example.com", password="x")


class TestAccess:
    def test_anonymous_is_sent_to_login(self, client):
        response = client.get(CONSOLE)
        assert response.status_code == 302
        assert response["Location"].startswith("/login/")

    def test_anonymous_gets_403_from_the_endpoint(self, client):
        """A script must get a status it can check, not a redirect into an HTML login page."""
        assert client.get(JSON).status_code == 403

    @pytest.mark.parametrize("url", [CONSOLE, JSON])
    def test_ordinary_user_is_refused(self, client, ordinary, url):
        client.force_login(ordinary)
        assert client.get(url).status_code == 403

    @pytest.mark.parametrize("url", [CONSOLE, JSON])
    def test_superuser_is_admitted(self, client, superuser, url):
        client.force_login(superuser)
        assert client.get(url).status_code == 200

    @override_settings(HQ={"ACCESS_TEST": "tests.test_views.allow_everyone"})
    def test_custom_predicate_is_honoured(self, client):
        assert client.get(CONSOLE).status_code == 200

    @override_settings(HQ={"ACCESS_TEST": "tests.nonexistent.predicate"})
    def test_a_bad_predicate_raises_rather_than_widening_access(self, client, superuser):
        from django.core.exceptions import ImproperlyConfigured

        client.force_login(superuser)
        with pytest.raises(ImproperlyConfigured):
            client.get(CONSOLE)


def allow_everyone(user):
    return True


class TestNeverCache:
    @pytest.mark.parametrize("url", [CONSOLE, JSON])
    def test_responses_are_never_cached(self, client, superuser, url):
        """A reused document asks for the static assets of the deploy it came from."""
        client.force_login(superuser)
        cache_control = client.get(url)["Cache-Control"]
        assert "no-store" in cache_control
        assert "max-age=0" in cache_control


class TestRendering:
    def test_default_panels_render(self, client, superuser):
        client.force_login(superuser)
        content = client.get(CONSOLE).content.decode()
        for slug in ("release", "runtime", "migrations", "storage"):
            assert f'data-module="{slug}"' in content

    @override_settings(HQ={"MODULES": ALL_MODULES, "STORAGE": {"DISK_PATH": "."}})
    def test_every_panel_renders_its_own_content(self, client, superuser):
        """A panel given the wrong context shape does not raise -- a missing key in a Django
        template is silently falsy, so it renders an empty card instead. Each panel therefore
        has to be checked for something only it produces."""
        client.force_login(superuser)
        content = client.get(CONSOLE).content.decode()

        markers = {
            "release": "hq-facts",  # the commit/subject/timestamp list
            "runtime": "hq-flag",  # the DEBUG flag
            "migrations": "hq-ok",  # "Everything applied."
            "storage": "hq-donut",  # the charts
            "environment_variables": "hq-env-list",
            "django_settings": "hq-env-count",
        }
        for slug, marker in markers.items():
            assert marker in content, f"the {slug} panel rendered without its content"

    def test_no_external_scripts(self, client, superuser):
        """The console is most useful when things are broken -- no CDN in the way."""
        client.force_login(superuser)
        content = client.get(CONSOLE).content.decode()
        assert "unpkg.com" not in content
        assert "cdnjs" not in content
        assert '<script src="/static/hq/' in content

    def test_icons_are_inlined(self, client, superuser):
        client.force_login(superuser)
        content = client.get(CONSOLE).content.decode()
        assert "data-lucide" not in content  # nothing left for a CDN script to hydrate
        assert '<svg class="hq-icon"' in content

    def test_links_survive_a_custom_mount(self, client, superuser):
        """The suite mounts at /console/ under the namespace "console" on purpose."""
        client.force_login(superuser)
        assert JSON in client.get(CONSOLE).content.decode()

    def test_no_navigation(self, client, superuser):
        """Modules are panels on this page, not pages -- there is nowhere to navigate to."""
        client.force_login(superuser)
        assert 'class="hq-nav"' not in client.get(CONSOLE).content.decode()

    @override_settings(HQ={"SITE_NAME": "Widget", "HOME_URL": "/somewhere/"})
    def test_branding_is_applied(self, client, superuser):
        client.force_login(superuser)
        content = client.get(CONSOLE).content.decode()
        assert "· Widget" in content
        assert 'href="/somewhere/"' in content

    def test_brand_mark_is_inert_without_a_home_url(self, client, superuser):
        client.force_login(superuser)
        assert '<span class="brand-mark">' in client.get(CONSOLE).content.decode()

    def test_dumps_are_absent_by_default(self, client, superuser):
        client.force_login(superuser)
        content = client.get(CONSOLE).content.decode()
        assert "Environment variables" not in content
        assert "Django settings" not in content

    @override_settings(HQ={"MODULES": ALL_MODULES})
    def test_dumps_appear_when_listed(self, client, superuser):
        client.force_login(superuser)
        content = client.get(CONSOLE).content.decode()
        assert "Environment variables" in content
        assert "Django settings" in content

    @override_settings(HQ={"MODULES": ALL_MODULES})
    def test_a_secret_never_reaches_the_page(self, client, superuser, monkeypatch):
        monkeypatch.setenv("MY_API_TOKEN", "super-secret-value")
        client.force_login(superuser)
        assert "super-secret-value" not in client.get(CONSOLE).content.decode()

    @override_settings(HQ={"ENVIRONMENT": "Production Box"})
    def test_environment_leads_the_tile_strip_and_marks_the_body(self, client, superuser):
        client.force_login(superuser)
        content = client.get(CONSOLE).content.decode()
        assert 'data-environment="production-box"' in content
        assert "env-production-box" in content


class TestJSONContract:
    def test_shape_is_the_module_list(self, client, superuser):
        client.force_login(superuser)
        payload = client.get(JSON).json()
        assert set(payload) == {"environment", "release", "runtime", "migrations", "storage"}

    @override_settings(HQ={"MODULES": ALL_MODULES})
    def test_listing_a_module_adds_its_key(self, client, superuser):
        client.force_login(superuser)
        payload = client.get(JSON).json()
        assert "environment_variables" in payload
        assert "django_settings" in payload

    def test_keys_do_not_move_under_translation(self, client, superuser):
        """Page text is free to be translated; a field a script reads is not."""
        client.force_login(superuser)
        with override_language("sk"):
            payload = client.get(JSON).json()
        assert "python" in payload["runtime"]["versions"]

    def test_every_0_1_0_fact_survived_the_restructure(self, client, superuser):
        """The rename must not have quietly dropped anything a reader depended on."""
        client.force_login(superuser)
        payload = client.get(JSON).json()

        assert set(payload["release"]) >= {
            "version",
            "commits_since_tag",
            "build",
            "commit",
            "repository",
            "sentry",
            "deployed_at",
            "pipeline",
        }
        assert set(payload["release"]["commit"]) == {"sha", "short", "url", "subject", "branch", "committed_at"}
        assert set(payload["release"]["build"]) == {"number", "url", "built_at"}
        assert set(payload["runtime"]) == {"container_id", "uptime_seconds", "debug", "versions"}
        assert set(payload["storage"]) == {
            "disk_total_mb",
            "disk_used_mb",
            "disk_free_mb",
            "database_mb",
            "media_mb",
        }
        assert payload["migrations"] == {"pending": []}

    def test_dumps_are_absent_by_default(self, client, superuser):
        """The endpoint is the easier of the two to pipe somewhere it should not go."""
        client.force_login(superuser)
        payload = client.get(JSON).json()
        assert "environment_variables" not in payload
        assert "django_settings" not in payload
