"""The process actually serving this request.

Everything the release module reports describes the *image*. This describes what is running out
of it: which container answered, how long it has been up, and what versions it really has as
opposed to what the lock file asks for. An image built before a dependency bump keeps serving
the old version quite happily, and the lock file will not say so.
"""

from __future__ import annotations

import logging
import platform

import django
from django.conf import settings
from django.db import DatabaseError, connection
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from hq.caching import per_request
from hq.formatting import format_duration
from hq.icons import BRAND_ICONS
from hq.modules.release import buildinfo
from hq.modules.release.facts import _comparable

logger = logging.getLogger(__name__)

# How to ask each backend its version. SQLite answers from the driver rather than a query, so it
# carries None instead of SQL. Anything not listed here simply has no row -- a version the page
# cannot read is better left out than guessed at.
DATABASE_VERSION_SQL = {
    "postgresql": ("PostgreSQL", "postgresql", "SHOW server_version"),
    "mysql": ("MySQL", None, "SELECT VERSION()"),
    "sqlite": ("SQLite", None, None),
}


def database_version():
    """The database server's own version, or ``None`` if it cannot be asked.

    Read over the live connection, so it is the entry most likely to fail -- and this page is
    precisely the one you open when something is wrong. A dead database drops its row instead of
    taking the page down with it.
    """
    entry = DATABASE_VERSION_SQL.get(connection.vendor)

    if not entry:
        return None

    label, brand, sql = entry

    if sql is None:
        # SQLite has no server to ask; the driver knows its own version.
        version = getattr(connection.Database, "sqlite_version", None)
        return {"key": connection.vendor, "label": label, "value": version, "brand": None} if version else None

    try:
        with connection.cursor() as cursor:
            cursor.execute(sql)
            # PostgreSQL answers "18.4 (Debian 18.4-1.pgdg13+1)" -- the packaging half repeats
            # the operating-system row above it.
            value = cursor.fetchone()[0].split()[0]
    except (DatabaseError, IndexError, TypeError):
        logger.warning("HQ could not read the %s server version", label, exc_info=True)
        return None

    return {"key": connection.vendor, "label": label, "value": value, "brand": BRAND_ICONS.get(brand or "")}


def runtime_versions():
    """What is actually running, as opposed to what the lock file asks for.

    Each entry carries a stable ``key`` alongside its display ``label``: the page renders the
    label, the JSON endpoint keys off the other, so translating the page can never rename a field
    a script is reading. ``brand`` is the logo, or ``None`` where there is none -- the template
    falls back to a generic mark rather than dropping the column out of alignment.
    """
    versions = [
        {"key": "python", "label": "Python", "value": platform.python_version(), "brand": BRAND_ICONS.get("python")},
        {"key": "django", "label": "Django", "value": django.get_version(), "brand": BRAND_ICONS.get("django")},
    ]

    distribution = buildinfo.os_release()
    if distribution:
        # The logo is looked up by the distribution's own id, so it cannot end up contradicting
        # the name printed next to it.
        versions.insert(
            0,
            {
                "key": "os",
                "label": _("System"),
                "value": distribution,
                "brand": BRAND_ICONS.get(buildinfo.os_id() or ""),
            },
        )

    database = database_version()
    if database:
        versions.append(database)

    return versions


@per_request
def runtime_facts(request=None):
    """Container id, uptime, DEBUG and the live versions."""
    # Uptime is the deploy instant read as a length rather than a point. It sits with the runtime
    # rather than beside the timestamp it comes from, so the two are not the same sentence
    # printed twice -- and it belongs here because it is a property of the process, not the image.
    deployed_at = _comparable(buildinfo.build_info()["deployed_at"])
    uptime_seconds = (timezone.now() - deployed_at).total_seconds() if deployed_at else None

    return {
        "container_id": buildinfo.container_id(),
        "uptime_seconds": uptime_seconds,
        "uptime": format_duration(uptime_seconds) if uptime_seconds is not None else None,
        "debug": settings.DEBUG,
        "runtime": runtime_versions(),
        "docker_icon": BRAND_ICONS.get("docker"),
    }
