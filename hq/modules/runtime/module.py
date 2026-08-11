"""Registration of the runtime module."""

from __future__ import annotations

from django.utils.translation import gettext_lazy as _

from hq.modules.runtime.facts import runtime_facts
from hq.registry import HQModule


class RuntimeModule(HQModule):
    """The container that served this request, and the versions it runs on."""

    slug = "runtime"
    label = _("Runtime")
    icon = "server"
    # Half-width: a label-and-value list is narrow, and a full-width strip left two thirds of
    # the row empty. It pairs with whatever half-width panel follows it.
    width = "half"

    def get_panel(self, request):
        return {"template": "hq/panels/runtime.html", "context": runtime_facts(request)}

    def get_json(self, request):
        facts = runtime_facts(request)

        return {
            "container_id": facts["container_id"],
            "uptime_seconds": facts["uptime_seconds"],
            "debug": facts["debug"],
            # Keyed off `key`, never the translated label.
            "versions": {entry["key"]: entry["value"] for entry in facts["runtime"]},
        }
