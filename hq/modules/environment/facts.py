"""Every variable the process was handed, with the secret ones reduced to a fingerprint."""

from __future__ import annotations

import os

from django.views.debug import SafeExceptionReporterFilter

from hq.caching import per_request
from hq.redaction import fingerprint


@per_request
def environment_variables(request=None):
    """Every variable, with the secret ones reduced to a fingerprint.

    What counts as secret is Django's own ``hidden_settings`` pattern
    (``API|AUTH|TOKEN|KEY|SECRET|PASS|SIGNATURE|HTTP_COOKIE``) rather than a list kept here -- a
    variable added later with ``_TOKEN`` in its name is hidden because of what it is called, not
    because somebody remembered to add it.

    The fingerprint is what makes this worth showing at all. After rotating a key you want to
    know whether the container picked the new one up, and comparing eight hex characters answers
    that without the value appearing on a page, in the JSON, in a screenshot, or -- via
    ``send_default_pii`` and Sentry's local-variable capture -- in an exception report.

    Redaction happens inside the comprehension on purpose. No local variable ever holds a secret,
    so there is nothing for a traceback to carry away.
    """
    hidden = SafeExceptionReporterFilter.hidden_settings

    return [
        (
            {"name": name, "hidden": True, "set": bool(value), "fingerprint": fingerprint(name, value)}
            if hidden.search(name)
            else {"name": name, "hidden": False, "value": value}
        )
        for name, value in sorted(os.environ.items())
    ]
