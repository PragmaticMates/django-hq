"""How full the box is, and what this application accounts for."""

from __future__ import annotations

import logging
import os
import shutil

from django.conf import settings
from django.db import DatabaseError, connection
from django.utils.translation import gettext_lazy as _

from hq import conf
from hq.caching import per_request
from hq.formatting import donut

logger = logging.getLogger(__name__)


def directory_size(path, budget=None):
    """Bytes under ``path``, or ``None`` if it is not there or is too big to measure.

    A plain walk, which costs nothing on the dozen files a typical media root holds. The budget
    is the guard for everyone else: past it this returns ``None`` and the panel says the
    directory was not measured, rather than holding a worker for half a minute walking someone's
    two-hundred-thousand-file upload tree every time the page is opened.
    """
    if not path or not os.path.isdir(path):
        return None

    total = 0
    counted = 0

    for root, _directories, files in os.walk(path):
        for name in files:
            counted += 1

            if budget and counted > budget:
                logger.info("HQ stopped measuring %s after %s files", path, budget)
                return None

            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                continue  # vanished between the listing and the stat

    return total


def database_size():
    """Bytes the application's own database occupies, or ``None`` where that cannot be asked."""
    if connection.vendor != "postgresql":
        return None

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_database_size(current_database())")
            return cursor.fetchone()[0]
    except (DatabaseError, IndexError, TypeError):
        logger.warning("HQ could not read the database size", exc_info=True)
        return None


@per_request
def storage_facts(request=None):
    """Two donuts, not one.

    The disk is measured in hundreds of gigabytes and this application in tens of megabytes. A
    single chart would give the database a slice thinner than a pixel, which is not a chart, it
    is a lie about scale. So the first says how full the box is, and the second what the
    application itself is made of.

    The measured path is usually ``MEDIA_ROOT``, and usually a bind mount -- which is what makes
    the first donut the real disk of the machine rather than anything container-shaped. Point
    ``DISK_PATH`` somewhere else when that is not true.
    """
    path = conf.module_setting("STORAGE", "DISK_PATH") or getattr(settings, "MEDIA_ROOT", None)

    usage = None
    if path:
        try:
            usage = shutil.disk_usage(path)
        except (OSError, TypeError, ValueError):
            logger.warning("HQ could not read disk usage for %s", path, exc_info=True)

    database = database_size()

    media = None
    measured = conf.module_setting("STORAGE", "MEASURE_DIRECTORY")
    if measured:
        media = directory_size(path, budget=conf.module_setting("STORAGE", "DIRECTORY_FILE_BUDGET"))

    facts = {
        "disk_total": usage.total if usage else None,
        "disk_used": usage.used if usage else None,
        "disk_free": usage.free if usage else None,
        "database": database,
        "media": media,
        "media_path": str(path) if path else None,
        "media_measured": bool(measured),
        "disk_chart": None,
        "application_chart": None,
    }

    if usage:
        facts["disk_chart"] = donut([(_("Used"), usage.used, "used"), (_("Free"), usage.free, "free")])

    if database is not None or media is not None:
        facts["application_chart"] = donut(
            [(_("Database"), database or 0, "database"), (_("Media"), media or 0, "media")],
        )

    return facts
