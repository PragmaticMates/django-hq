"""Template helpers for the console."""

from __future__ import annotations

from django import template
from django.utils.safestring import mark_safe

from hq.icons import FALLBACK_ICON, LUCIDE_ICONS

register = template.Library()


@register.inclusion_tag("hq/_icon.html")
def hq_icon(name, css_class="hq-icon"):
    """Render one interface icon inline.

    The markup is marked safe because every value in ``LUCIDE_ICONS`` is a static literal in this
    package -- see the warning in ``hq/icons.py``. An unknown name falls back to a generic mark
    rather than rendering nothing, so a typo leaves a visible hole instead of silently changing
    the alignment of everything beside it.
    """
    return {
        "markup": mark_safe(LUCIDE_ICONS.get(name) or LUCIDE_ICONS[FALLBACK_ICON]),  # noqa: S308
        "css_class": css_class,
    }
