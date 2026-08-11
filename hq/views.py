"""The console shell: the overview page, and the base every module page builds on."""

from __future__ import annotations

from django.urls import NoReverseMatch, reverse
from django.utils.decorators import method_decorator
from django.utils.translation import get_language
from django.views.decorators.cache import never_cache
from django.views.generic import TemplateView

from hq import conf
from hq.access import HQAccessMixin
from hq.registry import modules

#: Namespace assumed when a request somehow has no resolver match to read one from -- only
#: reachable from a directly-instantiated view in a test.
DEFAULT_NAMESPACE = "hq"


class HQContextMixin:
    """The chrome every console page needs: navigation, branding, stylesheets.

    A module page inherits this rather than assembling the head itself, so adding a stylesheet or
    a navigation entry happens in one place instead of once per module.
    """

    #: Slug of the module this view belongs to, used to mark the active navigation entry.
    module_slug: str | None = None

    @property
    def console_namespace(self) -> str:
        """The namespace this console was actually mounted under.

        Read from the request rather than hardcoded, because ``include("hq.urls",
        namespace="…")`` is the project's call and every link on the page has to survive it.
        ``namespaces`` is the full chain -- ``["hq", "status"]`` on a module page -- so the first
        entry is the console itself.
        """
        match = getattr(self.request, "resolver_match", None)
        namespaces = getattr(match, "namespaces", None) or []
        return namespaces[0] if namespaces else DEFAULT_NAMESPACE

    def module_url(self, slug: str, name: str = "index") -> str | None:
        try:
            return reverse(f"{self.console_namespace}:{slug}:{name}")
        except NoReverseMatch:
            return None

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        context["hq_modules"] = [
            {
                "slug": module.slug,
                "label": module.label,
                "icon": module.icon,
                "url": self.module_url(module.slug),
                "is_active": module.slug == self.module_slug,
                "module": module,
            }
            for module in modules()
            if module.is_available(self.request)
        ]
        context["hq_active"] = self.module_slug
        context["site_name"] = conf.get("SITE_NAME")
        context["home_url"] = conf.home_url()
        context["favicon_url"] = conf.static_url(conf.get("FAVICON"))
        context["fonts_url"] = conf.get("FONTS_URL")
        context["extra_css"] = conf.extra_css()
        # Passed explicitly rather than read from the template context: the i18n context
        # processor is not necessarily installed in the host project, and without it the
        # document would go out with an empty lang attribute.
        context["language_code"] = get_language()

        return context


@method_decorator(never_cache, name="dispatch")
class HQView(HQAccessMixin, HQContextMixin, TemplateView):
    """Base for every page in the console.

    Never-cached because these are private internal pages. Without an explicit header a browser
    is free to reuse a document heuristically, and a reused document then asks for the
    hash-named static assets of the deploy it came from -- which no longer exist, so the page
    renders unstyled at exactly the wrong moment.
    """


class OverviewView(HQView):
    """Landing page: one card per module, with whatever tiles each cares to contribute."""

    template_name = "hq/overview.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["cards"] = [
            dict(entry, tiles=entry["module"].get_tiles(self.request)) for entry in context["hq_modules"]
        ]
        return context
