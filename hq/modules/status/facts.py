"""Everything the status page reports, gathered in one place.

Both the page and its JSON twin read `status_facts()`, so they cannot drift apart: a fact added
here shows up in both, and a fact that stops being available stops being available in both.

The rule throughout is that a fact which cannot be read becomes ``None`` rather than an
exception. This is the page somebody opens *because* something is already wrong, and it has to
survive a dead database, a missing build directory and an unmounted disk well enough to say
which of them is the problem.
"""

from __future__ import annotations

import logging
import math
import os
import platform
import pprint
import shutil

import django
from django.conf import settings
from django.db import DatabaseError, connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy
from django.views.debug import SafeExceptionReporterFilter

from hq import conf
from hq.icons import BRAND_ICONS
from hq.modules.status import buildinfo, links

try:  # pragma: no cover - exercised by the "sentry absent" test through monkeypatching
    import sentry_sdk
except ImportError:
    sentry_sdk = None

logger = logging.getLogger(__name__)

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

# How to ask each backend its version. SQLite answers from the driver rather than a query, so it
# carries None instead of SQL. Anything not listed here simply has no row -- a version the page
# cannot read is better left out than guessed at.
DATABASE_VERSION_SQL = {
    "postgresql": ("PostgreSQL", "postgresql", "SHOW server_version"),
    "mysql": ("MySQL", None, "SELECT VERSION()"),
    "sqlite": ("SQLite", None, None),
}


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


def _comparable(value):
    """Reconcile a parsed timestamp with whatever ``timezone.now()`` will be.

    A build pipeline that writes its timestamp without an offset produces a naive datetime, and
    subtracting that from an aware ``now()`` is a TypeError -- a hard 500 on the status page of
    whoever's CI happens to format dates that way. Neither half of the mismatch is worth failing
    over, so both directions are reconciled here rather than in ``buildinfo``, which has no
    Django and therefore no idea what ``USE_TZ`` is.
    """
    if value is None:
        return None

    if settings.USE_TZ:
        return timezone.make_aware(value) if timezone.is_naive(value) else value

    return timezone.make_naive(value) if timezone.is_aware(value) else value


def pipeline_stages(committed_at, built_at, deployed_at):
    """The commit -> build -> deploy span, as proportional segments.

    Only this span, and deliberately not "running since": the pipeline takes minutes while a
    release stays live for days, so putting both on one linear axis would collapse the part this
    is meant to show into a single pixel.

    ``seconds`` is what the template hands the bar to size itself by; the labels carry the real
    figures, so a segment too thin to see still says what it was.
    """
    if not (committed_at and built_at and deployed_at):
        return None

    to_build = (built_at - committed_at).total_seconds()
    to_deploy = (deployed_at - built_at).total_seconds()

    if to_build < 0 or to_deploy < 0:
        return None  # clocks disagree; a bar drawn from this would be fiction

    return {
        "stages": [
            {"key": "build", "label": _("Commit → build"), "seconds": to_build, "text": format_duration(to_build)},
            {"key": "deploy", "label": _("Build → deploy"), "seconds": to_deploy, "text": format_duration(to_deploy)},
        ],
        "total_seconds": to_build + to_deploy,
        "total": format_duration(to_build + to_deploy),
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
        logger.warning("Status page could not read the %s server version", label, exc_info=True)
        return None

    return {"key": connection.vendor, "label": label, "value": value, "brand": BRAND_ICONS.get(brand or "")}


def runtime_versions():
    """What is actually running, as opposed to what the lock file asks for.

    The distinction is the whole value: an image built before a dependency bump keeps serving the
    old version quite happily, and the lock file will not say so.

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


def directory_size(path, budget=None):
    """Bytes under ``path``, or ``None`` if it is not there or is too big to measure.

    A plain walk, which costs nothing on the dozen files a typical media root holds. The budget
    is the guard for everyone else: past it this returns ``None`` and the card says the directory
    was not measured, rather than holding a worker for half a minute walking someone's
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
                logger.info("Status page stopped measuring %s after %s files", path, budget)
                return None

            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                continue  # vanished between the listing and the stat

    return total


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


def database_size():
    """Bytes the application's own database occupies, or ``None`` where that cannot be asked."""
    if connection.vendor != "postgresql":
        return None

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_database_size(current_database())")
            return cursor.fetchone()[0]
    except (DatabaseError, IndexError, TypeError):
        logger.warning("Status page could not read the database size", exc_info=True)
        return None


def storage_facts():
    """Two donuts, not one: the disk is measured in hundreds of gigabytes and what this
    application occupies in tens of megabytes.

    A single chart holding both would give the database a slice thinner than a pixel, which is
    not a chart, it is a lie about scale. So the first says how full the box is, and the second
    what the application itself is made of.

    The measured path is usually ``MEDIA_ROOT``, and usually a bind mount -- which is what makes
    the first donut the real disk of the machine rather than anything container-shaped. Point
    ``DISK_PATH`` somewhere else when that is not true.
    """
    path = conf.status("DISK_PATH") or getattr(settings, "MEDIA_ROOT", None)

    usage = None
    if path:
        try:
            usage = shutil.disk_usage(path)
        except (OSError, TypeError, ValueError):
            logger.warning("Status page could not read disk usage for %s", path, exc_info=True)

    database = database_size()

    media = None
    measured = conf.status("MEASURE_DIRECTORY")
    if measured:
        media = directory_size(path, budget=conf.status("DIRECTORY_FILE_BUDGET"))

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


def django_settings():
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


def environment_variables():
    """Every variable the process was handed, with the secret ones reduced to a fingerprint.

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


def pending_migrations():
    """The whole plan, not a count -- a bare number says something is wrong without saying what.

    ``None`` means the question could not be asked at all, which is a different answer from an
    empty list, and the page says so rather than claiming everything is applied.
    """
    try:
        executor = MigrationExecutor(connection)
        plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
    except DatabaseError:
        logger.warning("Status page could not read the migration plan", exc_info=True)
        return None

    return [{"app": migration.app_label, "name": migration.name} for migration, _backwards in plan]


def sentry_release_in_use():
    """The release Sentry files events under, or ``None`` when it is not reporting at all.

    Asked of the SDK rather than rebuilt from `buildinfo.sentry_release()`. Without a DSN the
    client records nothing, and printing a release beside that would advertise reporting that is
    not happening. This way the tile is empty exactly when Sentry is.

    ``get_client()`` is 2.x; 1.x kept the client on the hub. Both are probed rather than either
    being required, because the SDK is an optional dependency and the version installed is the
    host project's choice.
    """
    if sentry_sdk is None:
        return None

    get_client = getattr(sentry_sdk, "get_client", None)

    if get_client is not None:
        client = get_client()
    else:  # pragma: no cover - only reachable on sentry-sdk 1.x
        hub = getattr(sentry_sdk, "Hub", None)
        client = hub.current.client if hub else None

    if client is None:
        return None

    is_active = getattr(client, "is_active", None)
    if is_active is not None and not is_active():
        return None

    return (getattr(client, "options", None) or {}).get("release")


def environment():
    """The deployment environment as a plain string, or ``None`` if the project has no notion of one.

    Resolved at request time and unwrapped with ``getattr(value, "value", value)`` so an Enum
    member, a callable and a bare string all work -- projects spell this differently, and a
    library that insisted on one spelling would just be a setting nobody could satisfy.
    """
    value = conf.status("ENVIRONMENT")

    if value is None:
        value = getattr(settings, "ENVIRONMENT", None)

    if callable(value):
        value = value()

    value = getattr(value, "value", value)
    return str(value) if value is not None else None


def status_facts():
    """Everything the status page and its JSON twin report, gathered once."""
    facts = buildinfo.build_info()

    for key in ("committed_at", "built_at", "deployed_at"):
        facts[key] = _comparable(facts[key])

    repo_url = conf.status("REPO_URL")
    provider = conf.status("PROVIDER") or links.detect_provider(repo_url)

    facts["repo_url"] = repo_url
    facts["repo_name"] = links.repo_name(repo_url)
    facts["provider"] = provider
    facts["commit_url"] = links.commit_url(repo_url, facts["commit"], provider, conf.status("COMMIT_URL_FORMAT"))
    facts["build_url"] = links.build_url(repo_url, facts["build_number"], provider, conf.status("BUILD_URL_FORMAT"))

    facts["environment"] = environment()
    # Slugified in Python so the template never builds a class name out of an arbitrary string.
    # The five known values have styles; anything else falls through to the data-environment
    # attribute on <body>, which is what EXTRA_CSS is for.
    facts["environment_slug"] = slugify(facts["environment"]) if facts["environment"] else None

    facts["sentry_release"] = sentry_release_in_use()
    facts["runtime"] = runtime_versions()
    facts["pipeline"] = pipeline_stages(facts["committed_at"], facts["built_at"], facts["deployed_at"])
    facts["debug"] = settings.DEBUG
    facts["storage"] = storage_facts()
    facts["migrations"] = pending_migrations()

    # Off unless the project asked for them. Both are computed only when shown, so a project that
    # leaves them off does not pay for a full settings walk on every page load either.
    facts["show_environment_variables"] = bool(conf.status("SHOW_ENVIRONMENT"))
    facts["show_django_settings"] = bool(conf.status("SHOW_SETTINGS"))
    facts["environment_variables"] = environment_variables() if facts["show_environment_variables"] else None
    facts["django_settings"] = django_settings() if facts["show_django_settings"] else None

    # Uptime is the same instant as "deployed", read as a length rather than a point. It sits
    # with the runtime rather than beside the timestamp it comes from, so the two are not the
    # same sentence printed twice.
    deployed_at = facts["deployed_at"]
    facts["uptime_seconds"] = (timezone.now() - deployed_at).total_seconds() if deployed_at else None
    facts["uptime"] = format_duration(facts["uptime_seconds"]) if facts["uptime_seconds"] is not None else None

    return facts
