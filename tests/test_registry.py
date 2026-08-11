"""The module seam: a second module must be able to appear without touching the console."""

import importlib

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings
from django.urls import clear_url_caches, path
from django.urls import reverse
from django.views.generic import TemplateView

from hq import registry
from hq.registry import HQModule

pytestmark = pytest.mark.django_db

STATUS_MODULE = "hq.modules.status.module.StatusModule"
DUMMY_MODULE = "tests.test_registry.DummyModule"


class DummyView(TemplateView):
    template_name = "hq/overview.html"


class DummyModule(HQModule):
    slug = "dummy"
    label = "Dummy"
    icon = "server"

    def get_urls(self):
        return [path("", DummyView.as_view(), name="index")]

    def get_tiles(self, request):  # noqa: ARG002
        return [{"label": "Answer", "value": "42", "modifier": "teal"}]


class UnavailableModule(DummyModule):
    slug = "unavailable"
    label = "Unavailable"

    def is_available(self, request):  # noqa: ARG002
        return False


class SlugLessModule(HQModule):
    label = "Nameless"


@pytest.fixture
def reload_urls():
    """Rebuild the URLconf, which is assembled from the registry at import time."""

    def _reload():
        registry.reset()
        importlib.reload(importlib.import_module("hq.urls"))
        importlib.reload(importlib.import_module("tests.urls"))
        clear_url_caches()

    _reload()
    yield _reload
    # Put the default back, or every later test inherits whatever this one configured.
    registry.reset()
    importlib.reload(importlib.import_module("hq.urls"))
    importlib.reload(importlib.import_module("tests.urls"))
    clear_url_caches()


@pytest.fixture
def superuser(db):
    return get_user_model().objects.create_superuser(username="root", email="root@example.com", password="x")


class TestLoading:
    def test_default_is_the_status_module(self):
        registry.reset()
        assert [module.slug for module in registry.modules()] == ["status"]

    @override_settings(HQ={"MODULES": [STATUS_MODULE, DUMMY_MODULE]})
    def test_order_follows_the_setting(self):
        registry.reset()
        assert [module.slug for module in registry.modules()] == ["status", "dummy"]

    @override_settings(HQ={"MODULES": [DUMMY_MODULE, STATUS_MODULE]})
    def test_order_is_reversible(self):
        registry.reset()
        assert [module.slug for module in registry.modules()] == ["dummy", "status"]

    @override_settings(HQ={"MODULES": []})
    def test_a_module_can_be_switched_off(self):
        registry.reset()
        assert registry.modules() == []

    @override_settings(HQ={"MODULES": ["tests.nonexistent.Module"]})
    def test_a_bad_path_raises_rather_than_being_skipped(self):
        """A module quietly missing is worse than a console that refuses to start."""
        registry.reset()
        with pytest.raises(ImproperlyConfigured, match="could not be imported"):
            registry.modules()

    @override_settings(HQ={"MODULES": ["tests.test_registry.SlugLessModule"]})
    def test_a_module_without_a_slug_raises(self):
        registry.reset()
        with pytest.raises(ImproperlyConfigured, match="no slug"):
            registry.modules()

    @override_settings(HQ={"MODULES": [DUMMY_MODULE, DUMMY_MODULE]})
    def test_duplicate_slugs_raise(self):
        registry.reset()
        with pytest.raises(ImproperlyConfigured, match="duplicate slugs"):
            registry.modules()


class TestSecondModule:
    @override_settings(HQ={"MODULES": [STATUS_MODULE, DUMMY_MODULE]})
    def test_its_urls_resolve(self, reload_urls, client, superuser):
        reload_urls()
        client.force_login(superuser)
        assert reverse("console:dummy:index") == "/console/dummy/"
        assert client.get("/console/dummy/").status_code == 200

    @override_settings(HQ={"MODULES": [STATUS_MODULE, DUMMY_MODULE]})
    def test_it_appears_on_the_overview_with_its_tiles(self, reload_urls, client, superuser):
        reload_urls()
        client.force_login(superuser)
        content = client.get("/console/").content.decode()
        assert "Dummy" in content
        assert "Answer" in content
        assert "42" in content

    @override_settings(HQ={"MODULES": [STATUS_MODULE, DUMMY_MODULE]})
    def test_navigation_appears_once_there_is_somewhere_to_go(self, reload_urls, client, superuser):
        reload_urls()
        client.force_login(superuser)
        content = client.get("/console/status/").content.decode()
        assert 'class="hq-nav"' in content
        assert "/console/dummy/" in content

    @override_settings(HQ={"MODULES": [STATUS_MODULE, "tests.test_registry.UnavailableModule"]})
    def test_an_unavailable_module_is_hidden_but_still_mounted(self, reload_urls, client, superuser):
        """Installed but unable to function is different from not installed."""
        reload_urls()
        client.force_login(superuser)
        assert "Unavailable" not in client.get("/console/").content.decode()
        assert client.get("/console/unavailable/").status_code == 200
