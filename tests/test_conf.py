"""Settings resolution, and the two places a bad value must not become a 500."""

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings

from hq import conf

pytestmark = pytest.mark.django_db


class TestDefaults:
    def test_unset_hq_still_gives_defaults(self):
        assert conf.get("MODULES") == conf.DEFAULT_MODULES
        assert conf.get("SITE_NAME") is None
        assert conf.get("EXTRA_CSS") == []

    @override_settings(HQ={"SITE_NAME": "Widget"})
    def test_naming_one_key_keeps_the_other_defaults(self):
        assert conf.get("SITE_NAME") == "Widget"
        assert conf.get("MODULES") == conf.DEFAULT_MODULES

    @override_settings(HQ={"STORAGE": {"DISK_PATH": "/srv/media"}})
    def test_module_settings_merge_one_level_deep(self):
        """Naming a single key must not wipe out the rest of that module's defaults."""
        assert conf.module_setting("STORAGE", "DISK_PATH") == "/srv/media"
        assert conf.module_setting("STORAGE", "DIRECTORY_FILE_BUDGET") == 5000
        assert conf.module_setting("STORAGE", "MEASURE_DIRECTORY") is True

    @override_settings(HQ={"RELEASE": {"REPO_URL": "https://github.com/acme/widget"}})
    def test_settings_nest_under_the_module_slug(self):
        assert conf.module_setting("RELEASE", "REPO_URL") == "https://github.com/acme/widget"
        assert conf.module_setting("RELEASE", "PROVIDER") is None


class TestStaticUrl:
    """`ManifestStaticFilesStorage` raises on an unknown path.

    In DEBUG the manifest is not consulted at all, so this can only ever fail in production --
    on the page somebody opened *because* production was already unhappy. Resolving in Python
    rather than with `{% static %}` on a template variable is what makes that survivable.
    """

    def test_missing_manifest_entry_becomes_none(self, monkeypatch):
        def raising(path):
            raise ValueError(f"Missing staticfiles manifest entry for '{path}'")

        monkeypatch.setattr(conf, "static", raising)
        assert conf.static_url("images/nope.svg") is None

    def test_none_path_is_none(self):
        assert conf.static_url(None) is None
        assert conf.static_url("") is None

    def test_a_real_path_passes_through(self, monkeypatch):
        monkeypatch.setattr(conf, "static", lambda path: f"/static/{path}")
        assert conf.static_url("images/favicon.svg") == "/static/images/favicon.svg"

    @override_settings(HQ={"EXTRA_CSS": ["css/a.css", "css/missing.css"]})
    def test_extra_css_drops_only_the_unresolvable_one(self, monkeypatch):
        def half_broken(path):
            if "missing" in path:
                raise ValueError("Missing staticfiles manifest entry")
            return f"/static/{path}"

        monkeypatch.setattr(conf, "static", half_broken)
        assert conf.extra_css() == ["/static/css/a.css"]

    @override_settings(HQ={"FAVICON": "images/missing.svg"})
    def test_page_still_renders_with_an_unresolvable_favicon(self, client, monkeypatch, django_user_model):
        def raising(path):
            raise ValueError(f"Missing staticfiles manifest entry for '{path}'")

        monkeypatch.setattr(conf, "static", raising)
        user = django_user_model.objects.create_superuser(username="root", email="r@e.com", password="x")
        client.force_login(user)

        response = client.get("/console/")

        assert response.status_code == 200
        assert 'rel="icon"' not in response.content.decode()


class TestHomeUrl:
    def test_none_by_default(self):
        assert conf.home_url() is None

    @override_settings(HQ={"HOME_URL": "/somewhere/"})
    def test_a_literal_path_is_used_as_is(self):
        assert conf.home_url() == "/somewhere/"

    @override_settings(HQ={"HOME_URL": "console:index"})
    def test_a_url_name_is_reversed(self):
        assert conf.home_url() == "/console/"

    @override_settings(HQ={"HOME_URL": "no:such:name"})
    def test_an_unreversable_name_falls_back_to_the_literal(self):
        """Better a link that 404s than a console that will not render at all."""
        assert conf.home_url() == "no:such:name"


class TestAccessTest:
    def test_default_is_superuser_only(self, django_user_model):
        from django.contrib.auth.models import AnonymousUser

        predicate = conf.access_test()
        superuser = django_user_model.objects.create_superuser(username="root", email="r@e.com", password="x")
        ordinary = django_user_model.objects.create_user(username="plain", email="p@e.com", password="x")

        assert predicate(superuser) is True
        assert predicate(ordinary) is False
        assert predicate(AnonymousUser()) is False
        assert predicate(None) is False

    @override_settings(HQ={"ACCESS_TEST": "tests.test_conf.allow_everyone"})
    def test_a_dotted_path_is_imported(self):
        assert conf.access_test() is allow_everyone

    @override_settings(HQ={"ACCESS_TEST": "tests.nope.predicate"})
    def test_a_bad_path_raises_rather_than_falling_back(self):
        """Falling back to the default would silently widen access on a typo."""
        with pytest.raises(ImproperlyConfigured):
            conf.access_test()


def allow_everyone(user):
    return True
