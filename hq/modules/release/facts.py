"""What the running image was built from, and when it went out.

Deliberately one module rather than two. "Which commit" and "when did it ship" read as separate
questions until you try to draw the line: the pipeline bar spans commit -> build -> deploy,
"ahead of tag" qualifies the commit but reads the version, and uptime derives from the deploy
time. Splitting them would cut through the middle of one story and rejoin it with shared helpers.
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from hq import conf
from hq.caching import per_request
from hq.formatting import format_duration
from hq.modules.release import buildinfo, links

try:  # pragma: no cover - exercised by the "sentry absent" test through monkeypatching
    import sentry_sdk
except ImportError:
    sentry_sdk = None

logger = logging.getLogger(__name__)


def _comparable(value):
    """Reconcile a parsed timestamp with whatever ``timezone.now()`` will be.

    A build pipeline that writes its timestamp without an offset produces a naive datetime, and
    subtracting that from an aware ``now()`` is a TypeError -- a hard 500 on the console of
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


@per_request
def release_facts(request=None):
    """Everything this module reports, gathered once per request."""
    facts = buildinfo.build_info()

    for key in ("committed_at", "built_at", "deployed_at"):
        facts[key] = _comparable(facts[key])

    repo_url = conf.module_setting("RELEASE", "REPO_URL")
    provider = conf.module_setting("RELEASE", "PROVIDER") or links.detect_provider(repo_url)

    facts["repo_url"] = repo_url
    facts["repo_name"] = links.repo_name(repo_url)
    facts["provider"] = provider
    facts["commit_url"] = links.commit_url(
        repo_url, facts["commit"], provider, conf.module_setting("RELEASE", "COMMIT_URL_FORMAT")
    )
    facts["build_url"] = links.build_url(
        repo_url, facts["build_number"], provider, conf.module_setting("RELEASE", "BUILD_URL_FORMAT")
    )

    facts["sentry_release"] = sentry_release_in_use()
    facts["pipeline"] = pipeline_stages(facts["committed_at"], facts["built_at"], facts["deployed_at"])

    return facts
