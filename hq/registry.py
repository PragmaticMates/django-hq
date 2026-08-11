"""The module seam.

A module is a **panel on one page**, not a page of its own. It contributes a template fragment,
a fragment of the JSON document, and optionally a few tiles for the strip at the top. The console
assembles them in the order ``HQ["MODULES"]`` lists, which is what lets a project choose both
what it sees and what it sees first without touching this package.

The contract stays deliberately small. Everything a module does is optional except having a slug:
a module that renders nothing and reports nothing is legal, merely useless.
"""

from __future__ import annotations

import functools

from django.core.exceptions import ImproperlyConfigured
from django.utils.module_loading import import_string

from hq import conf

#: Top-level keys the console itself owns in /hq/json/. A module slug may not collide with one,
#: because module data sits beside them rather than nested under a wrapper -- see ConsoleJSONView.
RESERVED_SLUGS = frozenset({"environment", "generated_at"})

#: A panel spans the whole grid, or half of it. Two consecutive half-width panels therefore sit
#: side by side, and the packing is CSS's job rather than the template's.
WIDTHS = frozenset({"full", "half"})


class HQModule:
    """One panel of the console."""

    #: Identity: the module's key in ``/hq/json/`` and the value projects list in ``MODULES``.
    slug: str = ""
    #: Human-readable heading for the panel.
    label: str = ""
    #: Key into ``hq.icons.LUCIDE_ICONS``.
    icon: str = "circle-dot"
    #: ``"full"`` or ``"half"`` -- how much of the panel grid this occupies.
    width: str = "full"

    def get_tiles(self, request) -> list:
        """Tiles for the strip at the top of the page. May be empty.

        Each is ``{"label": ..., "value": ..., "modifier": ...}``; ``modifier`` is a tile colour
        class (``accent``, ``violet``, ``gold``, ``teal``, ``rose``) or empty.
        """
        return []

    def get_panel(self, request) -> dict | None:
        """``{"template": ..., "context": {...}}``, or ``None`` to render nothing.

        The template is rendered with the returned context **only** -- no outer context leaks in,
        so a panel cannot accidentally depend on something another module happened to provide.
        """
        return None

    def get_json(self, request) -> dict | None:
        """This module's fragment of ``/hq/json/``, keyed under `slug`. ``None`` omits the key.

        Nothing here should be worded for display: the page's labels go through ``gettext`` and
        are free to be translated, while this is what scripts read. Timestamps ISO-8601 with
        their offset, durations in seconds.
        """
        return None

    def is_available(self, request) -> bool:
        """Whether this module can answer at all right now.

        Access is decided once for the whole console, not here -- this is for a module that is
        installed but cannot function, e.g. because the thing it reports on is not configured.
        An unavailable module contributes no tiles, no panel and no JSON.
        """
        return True

    def __repr__(self) -> str:
        return f"<{type(self).__name__}: {self.slug}>"


@functools.cache
def modules() -> list[HQModule]:
    """Every configured module, instantiated once, in the order the project listed them.

    A bad dotted path raises rather than being skipped: a module quietly missing from the console
    is worse than a console that refuses to start.
    """
    loaded = []

    for dotted in conf.get("MODULES") or []:
        try:
            module_class = import_string(dotted)
        except ImportError as exc:
            raise ImproperlyConfigured(f"HQ['MODULES'] could not be imported: {dotted}") from exc

        instance = module_class()

        if not instance.slug:
            raise ImproperlyConfigured(f"HQ module {dotted} has no slug")

        if instance.slug in RESERVED_SLUGS:
            raise ImproperlyConfigured(
                f"HQ module {dotted} uses the reserved slug '{instance.slug}'. "
                f"Reserved: {', '.join(sorted(RESERVED_SLUGS))}."
            )

        if instance.width not in WIDTHS:
            raise ImproperlyConfigured(
                f"HQ module {dotted} has width '{instance.width}'; expected one of {', '.join(sorted(WIDTHS))}."
            )

        loaded.append(instance)

    slugs = [module.slug for module in loaded]

    if len(slugs) != len(set(slugs)):
        raise ImproperlyConfigured(f"HQ modules have duplicate slugs: {sorted(slugs)}")

    return loaded


def reset() -> None:
    """Forget the loaded modules, so tests can vary ``HQ['MODULES']``."""
    modules.cache_clear()
