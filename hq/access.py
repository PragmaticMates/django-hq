"""Who may read the console.

One predicate for the whole console, resolved from ``HQ["ACCESS_TEST"]`` and defaulting to
superusers. Modules do not get their own gate: a console that is safe to open is safe to open,
and a per-module gate would invite a project to expose one section more widely than it meant to.
"""

from __future__ import annotations

from django.contrib.auth.mixins import UserPassesTestMixin

from hq import conf


class HQAccessMixin(UserPassesTestMixin):
    """Deny anyone the project's access test rejects.

    Anonymous users are redirected to ``settings.LOGIN_URL``; authenticated users who fail the
    test get a 403.
    """

    def test_func(self) -> bool:
        return conf.access_test()(self.request.user)


class HQJSONAccessMixin(HQAccessMixin):
    """The same gate, for endpoints that are read rather than looked at.

    ``raise_exception`` so a script gets a 403 it can check, instead of a 302 into an HTML login
    page that would parse as a successful response returning nonsense.
    """

    raise_exception = True
