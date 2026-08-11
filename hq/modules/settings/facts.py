"""Every Django setting, cleansed by Django's own filter."""

from __future__ import annotations

import pprint

from django.conf import settings
from django.views.debug import SafeExceptionReporterFilter

from hq.caching import per_request
from hq.redaction import fingerprint


@per_request
def django_settings(request=None):
    """Every setting, cleansed by Django's own filter, secrets shown as a fingerprint.

    ``get_safe_settings()`` is used rather than a walk of ``dir(settings)`` because it recurses:
    a password nested in ``DATABASES`` or an ``access_key`` inside ``STORAGES["OPTIONS"]`` is
    cleansed too, and those are exactly the ones a hand-rolled version forgets.

    Where the whole setting was cleansed and is a plain string, the fingerprint goes back in, so
    ``SECRET_KEY`` reads the same way as it does in the environment list beside it.
    """
    reporter = SafeExceptionReporterFilter()
    safe = reporter.get_safe_settings()

    return [
        (
            {
                "name": name,
                "hidden": True,
                "set": bool(getattr(settings, name, None)),
                "fingerprint": fingerprint(name, getattr(settings, name, None)),
            }
            if safe[name] == reporter.cleansed_substitute
            else {"name": name, "hidden": False, "value": pprint.pformat(safe[name], width=76)}
        )
        for name in sorted(safe)
    ]
