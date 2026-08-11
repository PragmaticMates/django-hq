"""Registration of the environment-variables module.

Not in the default MODULES list. Putting every variable the process was handed on a screen is a
considered choice in a private project, not something a library should decide for someone else --
listing this module is how a project makes that choice, and not listing it means the walk never
happens at all.
"""

from __future__ import annotations

from django.utils.translation import gettext_lazy as _

from hq.modules.environment.facts import environment_variables
from hq.registry import HQModule


class EnvironmentModule(HQModule):
    """Every environment variable, secrets shown as a fingerprint."""

    slug = "environment_variables"
    label = _("Environment variables")
    icon = "sliders-horizontal"

    def get_panel(self, request):
        return {
            "template": "hq/panels/secret_list.html",
            "context": {"entries": environment_variables(request), "list_title": self.label, "list_icon": self.icon},
        }

    def get_json(self, request):
        # Redacted identically to the panel, and absent for the same reasons -- an endpoint is
        # the easier of the two to pipe somewhere it should not go, so it never carries more
        # than the page it mirrors.
        return {"entries": environment_variables(request)}
