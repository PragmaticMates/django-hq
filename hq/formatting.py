"""Presentation helpers shared by more than one module.

Kept out of the modules themselves because two of them format durations and two draw donuts, and
a helper copied twice is a helper free to diverge.
"""

from __future__ import annotations

import math

from django.utils.translation import pgettext_lazy

# Radius of the storage donuts, in the SVG's own units -- the viewBox is sized from it, so this
# is the only number that decides how big they are drawn.
DONUT_RADIUS = 54

# Abbreviations rather than words, and marked with context because a translator seeing a bare
# "d" has no way to know it means days. Abbreviating also sidesteps plural agreement, which some
# target languages decline by count in ways a simple f-string cannot express.
DURATION_UNITS = (
    (pgettext_lazy("duration unit", "d"), 86400),
    (pgettext_lazy("duration unit", "h"), 3600),
    (pgettext_lazy("duration unit", "min"), 60),
    (pgettext_lazy("duration unit", "s"), 1),
)


def format_duration(seconds):
    """A duration as the two largest units that carry information: "3 d 5 h", "18 min 42 s"."""
    seconds = int(max(seconds, 0))
    units = DURATION_UNITS

    if seconds < 60:
        return f"{seconds} {units[-1][0]}"

    # The largest unit that fits, plus the one directly below it -- adjacent, so an exact two
    # hours reads "2 h" and never "2 h 5 s", which would look like the minutes went missing.
    for index, (label, size) in enumerate(units):
        count = seconds // size

        if count:
            below_label, below_size = units[index + 1]
            below = seconds % size // below_size
            return f"{count} {label} {below} {below_label}" if below else f"{count} {label}"

    return f"{seconds} {units[-1][0]}"


def format_bytes(value):
    """A byte count in the largest unit that leaves a number worth reading."""
    size = float(value)

    for unit in ("B", "kB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024

    return f"{size:.1f} TB"


def donut(slices):
    """Turn ``(label, bytes, key)`` triples into the dash geometry an SVG donut is drawn from.

    Computed here rather than in the template: a circle's arc is a dash length against its
    circumference, and that is arithmetic the template language cannot do.
    """
    total = sum(value for _label, value, _key in slices)
    circumference = 2 * math.pi * DONUT_RADIUS
    rendered = []
    offset = 0.0

    for label, value, key in slices:
        length = circumference * value / total if total else 0
        rendered.append(
            {
                "label": label,
                "key": key,
                "text": format_bytes(value),
                "percent": round(100 * value / total, 1) if total else 0,
                "dash": f"{length:.3f} {circumference - length:.3f}",
                "offset": f"{-offset:.3f}",
            }
        )
        offset += length

    return {
        "slices": rendered,
        "total_text": format_bytes(total),
        "radius": DONUT_RADIUS,
        "circumference": round(circumference, 3),
    }
