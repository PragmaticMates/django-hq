"""Registration of the migrations module."""

from __future__ import annotations

from django.utils.translation import gettext_lazy as _

from hq.modules.migrations.facts import pending_migrations
from hq.registry import HQModule


class MigrationsModule(HQModule):
    """Migrations the code expects that the database has not applied."""

    slug = "migrations"
    label = _("Migrations")
    icon = "layers"
    # Half-width: "everything applied" is one line. It pairs with the runtime panel.
    width = "half"

    def get_panel(self, request):
        return {"template": "hq/panels/migrations.html", "context": {"migrations": pending_migrations(request)}}

    def get_json(self, request):
        # A list, so "nothing pending" is an empty one and "could not ask" is null.
        return {"pending": pending_migrations(request)}
