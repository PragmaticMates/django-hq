"""The module seam.

A console module is a slug, a label, an icon, some URLs, and optionally a few tiles for the
overview page. That is the whole contract, and it should stay that small until there is a second
and third module to learn from -- a registry designed for modules that do not exist yet is a
registry designed against guesses.

Modules are listed explicitly in ``HQ["MODULES"]``. No autodiscovery and no entry points: a list
is easy to read, easy to reorder, and lets a project switch a module off by deleting a line.
"""

from __future__ import annotations

import functools

from django.core.exceptions import ImproperlyConfigured
from django.utils.module_loading import import_string

from hq import conf


class HQModule:
    """One section of the console."""

    #: URL prefix and template namespace, e.g. ``"status"``.
    slug: str = ""
    #: Human-readable name, shown on the overview and in the navigation.
    label: str = ""
    #: Key into ``hq.icons.LUCIDE_ICONS``.
    icon: str = "circle-dot"

    def get_urls(self) -> list:
        """URL patterns, mounted under ``<console>/<slug>/``."""
        return []

    def get_tiles(self, request) -> list:  # noqa: ARG002
        """Summary tiles for the overview page. May be empty."""
        return []

    def is_available(self, request) -> bool:  # noqa: ARG002
        """Whether this module can answer at all right now.

        Access is decided once for the whole console, not here -- this is for a module that is
        installed but cannot function, e.g. because the thing it reports on is not configured.
        """
        return True

    def __repr__(self) -> str:
        return f"<{type(self).__name__}: {self.slug}>"


@functools.cache
def modules() -> list[HQModule]:
    """Every configured module, instantiated once.

    Cached because the list cannot change while the process lives, and the URLconf is built from
    it at import time. A bad dotted path raises rather than being skipped: a module quietly
    missing from the console is worse than a console that refuses to start.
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

        loaded.append(instance)

    slugs = [module.slug for module in loaded]

    if len(slugs) != len(set(slugs)):
        raise ImproperlyConfigured(f"HQ modules have duplicate slugs: {sorted(slugs)}")

    return loaded


def reset() -> None:
    """Forget the loaded modules, so tests can vary ``HQ['MODULES']``."""
    modules.cache_clear()
