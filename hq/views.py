"""The console: one page assembled from whatever modules the project listed, and its JSON twin."""

from __future__ import annotations

from django.http import JsonResponse
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.text import slugify
from django.utils.translation import get_language
from django.views.decorators.cache import never_cache
from django.views.generic import TemplateView, View

from hq import conf
from hq.access import HQAccessMixin, HQJSONAccessMixin
from hq.registry import modules


class HQContextMixin:
    """The chrome every console response needs: branding, stylesheets, environment."""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        environment = conf.environment()

        context["title"] = conf.get("TITLE")
        context["site_name"] = conf.get("SITE_NAME")
        context["home_url"] = conf.home_url()
        context["favicon_url"] = conf.static_url(conf.get("FAVICON"))
        context["fonts_url"] = conf.get("FONTS_URL")
        context["extra_css"] = conf.extra_css()
        context["environment"] = environment
        # Slugified in Python so the template never builds a class name out of an arbitrary
        # string. The five known values have styles; anything else falls through to the
        # data-environment attribute on <body>, which is what EXTRA_CSS is for.
        context["environment_slug"] = slugify(environment) if environment else None
        # Passed explicitly rather than read from the template context: the i18n context
        # processor is not necessarily installed in the host project, and without it the
        # document would go out with an empty lang attribute.
        context["language_code"] = get_language()

        return context


@method_decorator(never_cache, name="dispatch")
class ConsoleView(HQAccessMixin, HQContextMixin, TemplateView):
    """Every available module's tiles and panel, in the order the project listed them.

    Never-cached because these are private internal pages. Without an explicit header a browser
    is free to reuse a document heuristically, and a reused document then asks for the
    hash-named static assets of the deploy it came from -- which no longer exist, so the page
    renders unstyled at exactly the wrong moment.
    """

    template_name = "hq/console.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        request = self.request

        tiles = []
        panels = []

        for module in modules():
            if not module.is_available(request):
                continue

            tiles.extend(module.get_tiles(request) or [])

            panel = module.get_panel(request)
            if not panel:
                continue

            # Rendered here rather than with {% include %} in the page, because a panel is given
            # its own context and nothing else: a panel cannot accidentally come to depend on
            # something a neighbouring module happened to put in the shared context, and so
            # cannot break by being reordered or by having that neighbour removed.
            panels.append(
                {
                    "slug": module.slug,
                    "label": module.label,
                    "icon": module.icon,
                    "width": module.width,
                    "html": render_to_string(panel["template"], panel.get("context") or {}, request=request),
                }
            )

        context["tiles"] = tiles
        context["panels"] = panels
        # Reversed from the namespace this request actually resolved through, rather than a
        # hardcoded name: the console can be mounted under any prefix and any namespace, and a
        # literal here would break for everyone who mounts it somewhere else.
        namespace = getattr(request.resolver_match, "namespace", None)
        context["json_url"] = reverse(f"{namespace}:json") if namespace else reverse("json")

        return context


@method_decorator(never_cache, name="dispatch")
class ConsoleJSONView(HQJSONAccessMixin, View):
    """The same facts, for anything that reads rather than looks.

    Each module's fragment sits under its own slug, beside the console's own keys, so the
    document has the same shape as the page: add a module and a key appears, drop one and it is
    gone. Nothing here is worded for display, so translating the page can never rename a field
    a script reads.
    """

    def get(self, request, *args, **kwargs):
        payload = {"environment": conf.environment()}

        for module in modules():
            if not module.is_available(request):
                continue

            fragment = module.get_json(request)
            if fragment is not None:
                payload[module.slug] = fragment

        return JsonResponse(payload)
