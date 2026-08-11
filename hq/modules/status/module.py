"""Registration of the status module."""

from __future__ import annotations

from django.utils.translation import gettext_lazy as _

from hq.registry import HQModule


class StatusModule(HQModule):
    """Build, deployment, runtime and environment facts about the running container."""

    slug = "status"
    label = _("Status")
    icon = "rocket"

    def get_urls(self):
        from hq.modules.status import urls

        return urls.urlpatterns

    def get_tiles(self, request):  # noqa: ARG002
        """The three facts worth seeing without opening the module.

        Imported inside the method because collecting them touches the database, and the
        registry is built at URLconf import time -- long before a connection is a good idea.
        """
        from hq.modules.status.facts import environment, status_facts

        facts = status_facts()

        return [
            {"label": _("Version"), "value": facts["version"] or "—", "modifier": "accent"},
            {"label": _("Commit"), "value": facts["commit_short"] or "—", "modifier": "violet"},
            {"label": _("Environment"), "value": environment() or "—", "modifier": "gold"},
        ]
