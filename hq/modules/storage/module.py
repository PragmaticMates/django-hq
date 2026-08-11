"""Registration of the storage module."""

from __future__ import annotations

from django.utils.translation import gettext_lazy as _

from hq.modules.storage.facts import storage_facts
from hq.registry import HQModule


class StorageModule(HQModule):
    """Disk usage, and what this application accounts for."""

    slug = "storage"
    label = _("Storage")
    icon = "hard-drive"

    def get_panel(self, request):
        # Nested under `storage` rather than spread flat: the template reads `storage.disk_chart`,
        # and a missing key in a Django template is silently falsy -- so getting this wrong does
        # not raise, it just quietly renders a panel with no charts in it.
        return {"template": "hq/panels/storage.html", "context": {"storage": storage_facts(request)}}

    def get_json(self, request):
        facts = storage_facts(request)

        # Megabytes, not the donut geometry the panel draws from -- a reader wants the
        # measurement, not the arc it was turned into. The unit lives in the key because a bare
        # number leaves it to be guessed, and it is the same 1024-based megabyte the page prints,
        # so the two never disagree about the same disk.
        return {
            f"{key}_mb": (round(facts[key] / 1024**2, 1) if facts[key] is not None else None)
            for key in ("disk_total", "disk_used", "disk_free", "database", "media")
        }
