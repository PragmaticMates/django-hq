"""Test URLconf.

Mounted under a non-obvious prefix *and* a non-default namespace on purpose: every link the
console renders is reversed from the request rather than hardcoded, and a test suite that mounted
it at the documented ``hq/`` with the default namespace would never notice if that stopped being
true.
"""

from django.urls import include, path

urlpatterns = [
    path("console/", include("hq.urls", namespace="console")),
]
