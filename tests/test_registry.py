"""The module seam: panels are chosen and ordered entirely by HQ["MODULES"]."""

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings

from hq import registry
from hq.registry import HQModule

pytestmark = pytest.mark.django_db

RELEASE = "hq.modules.release.module.ReleaseModule"
RUNTIME = "hq.modules.runtime.module.RuntimeModule"
STORAGE = "hq.modules.storage.module.StorageModule"
DUMMY = "tests.test_registry.DummyModule"

#: Set by DummyModule every time its collector runs, so a test can prove an unlisted module is
#: never computed -- the whole point of choosing panels rather than hiding them.
CALLS = []


class DummyModule(HQModule):
    slug = "dummy"
    label = "Dummy"
    icon = "server"

    def get_tiles(self, request):
        CALLS.append("tiles")
        return [{"label": "Answer", "value": "42", "modifier": "teal"}]

    def get_panel(self, request):
        CALLS.append("panel")
        return {"template": "hq/panels/migrations.html", "context": {"migrations": []}}

    def get_json(self, request):
        CALLS.append("json")
        return {"answer": 42}


class HalfModule(DummyModule):
    slug = "half"
    width = "half"


class SilentModule(HQModule):
    """Legal, merely useless: contributes nothing at all."""

    slug = "silent"
    label = "Silent"


class UnavailableModule(DummyModule):
    slug = "unavailable"

    def is_available(self, request):
        return False


class SlugLessModule(HQModule):
    label = "Nameless"


class ReservedSlugModule(HQModule):
    slug = "environment"


class WideModule(HQModule):
    slug = "wide"
    width = "enormous"


@pytest.fixture(autouse=True)
def _reset_registry():
    CALLS.clear()
    registry.reset()
    yield
    registry.reset()


@pytest.fixture
def superuser(db):
    return get_user_model().objects.create_superuser(username="root", email="root@example.com", password="x")


class TestLoading:
    def test_default_omits_the_two_dumps(self):
        """Safe by default: a library must not put every setting on someone's screen."""
        assert [module.slug for module in registry.modules()] == ["release", "runtime", "migrations", "storage"]

    @override_settings(HQ={"MODULES": [RELEASE, DUMMY]})
    def test_order_follows_the_setting(self):
        assert [module.slug for module in registry.modules()] == ["release", "dummy"]

    @override_settings(HQ={"MODULES": [DUMMY, RELEASE]})
    def test_order_is_reversible(self):
        assert [module.slug for module in registry.modules()] == ["dummy", "release"]

    @override_settings(HQ={"MODULES": []})
    def test_every_module_can_be_switched_off(self):
        assert registry.modules() == []

    @override_settings(HQ={"MODULES": ["tests.nonexistent.Module"]})
    def test_a_bad_path_raises_rather_than_being_skipped(self):
        """A module quietly missing is worse than a console that refuses to start."""
        with pytest.raises(ImproperlyConfigured, match="could not be imported"):
            registry.modules()

    @override_settings(HQ={"MODULES": ["tests.test_registry.SlugLessModule"]})
    def test_a_module_without_a_slug_raises(self):
        with pytest.raises(ImproperlyConfigured, match="no slug"):
            registry.modules()

    @override_settings(HQ={"MODULES": [DUMMY, DUMMY]})
    def test_duplicate_slugs_raise(self):
        with pytest.raises(ImproperlyConfigured, match="duplicate slugs"):
            registry.modules()

    @override_settings(HQ={"MODULES": ["tests.test_registry.ReservedSlugModule"]})
    def test_a_reserved_slug_raises(self):
        """Module data sits beside the console's own keys, so a collision must be impossible."""
        with pytest.raises(ImproperlyConfigured, match="reserved slug"):
            registry.modules()

    @override_settings(HQ={"MODULES": ["tests.test_registry.WideModule"]})
    def test_an_unknown_width_raises(self):
        with pytest.raises(ImproperlyConfigured, match="width"):
            registry.modules()


class TestComposition:
    @override_settings(HQ={"MODULES": [RELEASE, DUMMY]})
    def test_a_module_contributes_panel_tiles_and_json(self, client, superuser):
        client.force_login(superuser)
        content = client.get("/console/").content.decode()
        assert 'data-module="dummy"' in content
        assert "Answer" in content and "42" in content
        assert client.get("/console/json/").json()["dummy"] == {"answer": 42}

    @override_settings(HQ={"MODULES": [RELEASE]})
    def test_an_unlisted_module_is_never_computed(self, client, superuser):
        """Not merely hidden. This is the cost argument for choosing panels."""
        client.force_login(superuser)
        client.get("/console/")
        client.get("/console/json/")
        assert CALLS == []

    @override_settings(HQ={"MODULES": [DUMMY, RELEASE]})
    def test_panel_order_follows_the_setting(self, client, superuser):
        client.force_login(superuser)
        content = client.get("/console/").content.decode()
        assert content.index('data-module="dummy"') < content.index('data-module="release"')

    @override_settings(HQ={"MODULES": [RELEASE, DUMMY]})
    def test_panel_order_is_reversible(self, client, superuser):
        client.force_login(superuser)
        content = client.get("/console/").content.decode()
        assert content.index('data-module="release"') < content.index('data-module="dummy"')

    @override_settings(HQ={"MODULES": ["tests.test_registry.HalfModule", RUNTIME]})
    def test_half_width_panels_get_the_half_slot(self, client, superuser):
        client.force_login(superuser)
        content = client.get("/console/").content.decode()
        assert content.count("hq-slot-half") == 2
        assert "hq-slot-full" not in content

    @override_settings(HQ={"MODULES": [STORAGE]})
    def test_full_width_is_the_default(self, client, superuser):
        client.force_login(superuser)
        assert "hq-slot-full" in client.get("/console/").content.decode()

    @override_settings(HQ={"MODULES": ["tests.test_registry.SilentModule", STORAGE]})
    def test_a_module_that_contributes_nothing_is_harmless(self, client, superuser):
        client.force_login(superuser)
        assert client.get("/console/").status_code == 200
        assert "silent" not in client.get("/console/json/").json()

    @override_settings(HQ={"MODULES": [RELEASE, "tests.test_registry.UnavailableModule"]})
    def test_an_unavailable_module_contributes_nothing(self, client, superuser):
        """Installed but unable to function is different from not installed."""
        client.force_login(superuser)
        content = client.get("/console/").content.decode()
        assert 'data-module="unavailable"' not in content
        assert "unavailable" not in client.get("/console/json/").json()
        assert CALLS == []

    @override_settings(HQ={"MODULES": []})
    def test_an_empty_console_says_so_rather_than_rendering_blank(self, client, superuser):
        client.force_login(superuser)
        assert "No console modules are configured" in client.get("/console/").content.decode()
