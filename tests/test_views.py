"""The console as a user and as a script meet it."""

import json

import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.utils.translation import override as override_language

pytestmark = pytest.mark.django_db

STATUS = "/console/status/"
STATUS_JSON = "/console/status/json/"
OVERVIEW = "/console/"


@pytest.fixture
def superuser(db):
    return get_user_model().objects.create_superuser(username="root", email="root@example.com", password="x")


@pytest.fixture
def staff(db):
    return get_user_model().objects.create_user(username="plain", email="plain@example.com", password="x")


class TestAccess:
    @pytest.mark.parametrize("url", [OVERVIEW, STATUS])
    def test_anonymous_is_sent_to_login(self, client, url):
        response = client.get(url)
        assert response.status_code == 302
        assert response["Location"].startswith("/login/")

    def test_anonymous_gets_403_from_the_endpoint(self, client):
        """A script must get a status it can check, not a redirect into an HTML login page."""
        assert client.get(STATUS_JSON).status_code == 403

    @pytest.mark.parametrize("url", [OVERVIEW, STATUS, STATUS_JSON])
    def test_ordinary_user_is_refused(self, client, staff, url):
        client.force_login(staff)
        assert client.get(url).status_code == 403

    @pytest.mark.parametrize("url", [OVERVIEW, STATUS, STATUS_JSON])
    def test_superuser_is_admitted(self, client, superuser, url):
        client.force_login(superuser)
        assert client.get(url).status_code == 200

    @override_settings(HQ={"ACCESS_TEST": "tests.test_views.allow_everyone"})
    def test_custom_predicate_is_honoured(self, client):
        assert client.get(STATUS).status_code == 200

    @override_settings(HQ={"ACCESS_TEST": "tests.nonexistent.predicate"})
    def test_a_bad_predicate_raises_rather_than_widening_access(self, client, superuser):
        from django.core.exceptions import ImproperlyConfigured

        client.force_login(superuser)
        with pytest.raises(ImproperlyConfigured):
            client.get(STATUS)


def allow_everyone(user):  # noqa: ARG001 - referenced by dotted path above
    return True


class TestNeverCache:
    @pytest.mark.parametrize("url", [OVERVIEW, STATUS, STATUS_JSON])
    def test_responses_are_never_cached(self, client, superuser, url):
        """A reused document asks for the static assets of the deploy it came from."""
        client.force_login(superuser)
        cache_control = client.get(url)["Cache-Control"]
        assert "no-store" in cache_control
        assert "max-age=0" in cache_control


class TestRendering:
    def test_status_page_renders(self, client, superuser):
        client.force_login(superuser)
        content = client.get(STATUS).content.decode()
        assert "Website status" in content
        assert "Runtime" in content
        assert "Migrations" in content

    def test_no_external_scripts(self, client, superuser):
        """The console is most useful when things are broken -- no CDN in the way."""
        client.force_login(superuser)
        content = client.get(STATUS).content.decode()
        assert "unpkg.com" not in content
        assert "cdnjs" not in content
        assert "<script src=\"/static/hq/" in content

    def test_icons_are_inlined(self, client, superuser):
        client.force_login(superuser)
        content = client.get(STATUS).content.decode()
        assert "data-lucide" not in content  # nothing left for a CDN script to hydrate
        assert "<svg class=\"hq-icon\"" in content

    def test_links_survive_a_custom_mount(self, client, superuser):
        """The suite mounts at /console/ under the namespace "console" on purpose."""
        client.force_login(superuser)
        content = client.get(STATUS).content.decode()
        assert STATUS_JSON in content

    @override_settings(HQ={"SITE_NAME": "Widget", "HOME_URL": "/somewhere/"})
    def test_branding_is_applied(self, client, superuser):
        client.force_login(superuser)
        content = client.get(STATUS).content.decode()
        assert "· Widget" in content
        assert 'href="/somewhere/"' in content

    def test_brand_mark_is_inert_without_a_home_url(self, client, superuser):
        client.force_login(superuser)
        content = client.get(STATUS).content.decode()
        assert '<span class="brand-mark">' in content

    def test_no_navigation_for_a_single_module(self, client, superuser):
        """One module would otherwise get a row of tabs with one tab in it."""
        client.force_login(superuser)
        assert 'class="hq-nav"' not in client.get(STATUS).content.decode()

    def test_dumps_are_absent_by_default(self, client, superuser):
        client.force_login(superuser)
        content = client.get(STATUS).content.decode()
        assert "Environment variables" not in content
        assert "Django settings" not in content

    @override_settings(HQ={"STATUS": {"SHOW_ENVIRONMENT": True, "SHOW_SETTINGS": True}})
    def test_dumps_appear_when_asked_for(self, client, superuser):
        client.force_login(superuser)
        content = client.get(STATUS).content.decode()
        assert "Environment variables" in content
        assert "Django settings" in content

    @override_settings(HQ={"STATUS": {"SHOW_ENVIRONMENT": True}})
    def test_a_secret_never_reaches_the_page(self, client, superuser, monkeypatch):
        monkeypatch.setenv("MY_API_TOKEN", "super-secret-value")
        client.force_login(superuser)
        assert "super-secret-value" not in client.get(STATUS).content.decode()


class TestJSONContract:
    def test_top_level_keys(self, client, superuser):
        client.force_login(superuser)
        payload = json.loads(client.get(STATUS_JSON).content)
        assert set(payload) == {
            "environment",
            "version",
            "commits_since_tag",
            "build",
            "commit",
            "container",
            "sentry",
            "runtime",
            "repository",
            "debug",
            "uptime_seconds",
            "storage",
            "pending_migrations",
            "environment_variables",
            "django_settings",
            "pipeline",
        }

    def test_keys_do_not_move_under_translation(self, client, superuser):
        """Page text is free to be translated; a field a script reads is not."""
        client.force_login(superuser)
        with override_language("sk"):
            payload = json.loads(client.get(STATUS_JSON).content)
        assert "runtime" in payload
        assert "python" in payload["runtime"]

    def test_pending_migrations_is_a_list_not_a_count(self, client, superuser):
        client.force_login(superuser)
        payload = json.loads(client.get(STATUS_JSON).content)
        assert payload["pending_migrations"] == []

    def test_build_number_is_numeric_or_null(self, client, superuser):
        client.force_login(superuser)
        payload = json.loads(client.get(STATUS_JSON).content)
        assert payload["build"]["number"] is None

    def test_storage_keys_carry_their_unit(self, client, superuser):
        client.force_login(superuser)
        payload = json.loads(client.get(STATUS_JSON).content)
        assert set(payload["storage"]) == {"disk_total_mb", "disk_used_mb", "disk_free_mb", "database_mb", "media_mb"}

    def test_dumps_are_absent_by_default(self, client, superuser):
        """The endpoint is the easier of the two to pipe somewhere it should not go."""
        client.force_login(superuser)
        payload = json.loads(client.get(STATUS_JSON).content)
        assert payload["environment_variables"] is None
        assert payload["django_settings"] is None


class TestOverview:
    def test_lists_the_module(self, client, superuser):
        client.force_login(superuser)
        content = client.get(OVERVIEW).content.decode()
        assert "Status" in content
        assert f'href="{STATUS}"' in content
