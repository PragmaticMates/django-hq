"""Registration of the Django-settings module.

Not in the default MODULES list, for the same reason as the environment module: a full settings
dump is a project's decision, and a module nobody lists is a walk nobody pays for.
"""

from __future__ import annotations

from django.utils.translation import gettext_lazy as _

from hq.modules.settings.facts import django_settings
from hq.registry import HQModule


class SettingsModule(HQModule):
    """Every Django setting, secrets shown as a fingerprint."""

    slug = "django_settings"
    label = _("Django settings")
    icon = "settings"

    def get_panel(self, request):
        return {
            "template": "hq/panels/secret_list.html",
            "context": {"entries": django_settings(request), "list_title": self.label, "list_icon": self.icon},
        }

    def get_json(self, request):
        return {"entries": django_settings(request)}
