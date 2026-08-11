"""Reducing a secret to something safe to put on a screen.

Shared by the environment and settings modules, which ask the same question of different sources.
"""

from __future__ import annotations

from django.utils.crypto import salted_hmac


def fingerprint(name, value):
    """Eight hex characters standing in for a secret, keyed to the name it is stored under.

    Enough to answer "did the container pick up the key I rotated" by comparison, and nothing
    more. Keyed off ``SECRET_KEY`` through ``salted_hmac`` rather than a bare digest, so the
    output cannot be reproduced by anyone who guesses the input -- which a plain SHA-256 of a
    short hand-chosen password very much can be. The name as salt stops two variables holding
    the same value from revealing that by matching.

    The secret only ever binds to this function's parameter, so a traceback from anywhere else
    has nothing to carry away.

    The algorithm is pinned rather than left to the default, which changes in Django 7.0. A
    fingerprint is only useful compared against another one, and an upgrade that quietly changed
    every value would make "the key I rotated last month" look rotated again.
    """
    return salted_hmac(name, value, algorithm="sha256").hexdigest()[:8] if value else None
