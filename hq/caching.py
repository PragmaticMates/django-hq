"""Memoising a collector for the life of one request.

A module is asked for its tiles and its panel during the same page render, and both want the
same facts. Without this the console would read ``/etc/os-release``, probe the database and walk
the disk twice per page -- once for the strip at the top and once for the card below it.

Not ``functools.cache``: these answers are only stable within a request. Uptime moves, the
migration plan can change, and a module that cached across requests would be reporting the state
of whenever it was first asked.
"""

from __future__ import annotations

import functools

#: Attribute the per-request store hangs off. Underscored because it is nobody else's business.
STORE = "_hq_facts"


def per_request(func):
    """Compute once per request, keyed on the function itself.

    Falls through to a plain call when there is no request to hang the store on, which keeps
    collectors usable from a management command or a test without special-casing.
    """

    @functools.wraps(func)
    def wrapper(request=None, *args, **kwargs):
        if request is None:
            return func(request, *args, **kwargs)

        store = getattr(request, STORE, None)
        if store is None:
            store = {}
            setattr(request, STORE, store)

        if func not in store:
            store[func] = func(request, *args, **kwargs)

        return store[func]

    return wrapper
