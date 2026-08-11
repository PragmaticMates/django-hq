"""The status page and its machine-readable twin."""

from __future__ import annotations

from django.http import JsonResponse
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.generic import View

from hq.access import HQJSONAccessMixin
from hq.icons import BRAND_ICONS
from hq.modules.status.facts import status_facts
from hq.views import HQView


class StatusView(HQView):
    """Which commit is live, when its image was built, and when this container came up."""

    template_name = "hq/status/status.html"
    module_slug = "status"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(status_facts())
        context["docker_icon"] = BRAND_ICONS.get("docker")
        # Reversed from the namespace this request actually resolved through, rather than a
        # hardcoded name: the console can be mounted under any prefix and any namespace, and a
        # literal here would break for everyone who mounts it somewhere else.
        namespace = self.request.resolver_match.namespace
        context["json_url"] = reverse(f"{namespace}:json") if namespace else reverse("json")
        return context


@method_decorator(never_cache, name="dispatch")
class StatusJSONView(HQJSONAccessMixin, View):
    """The same facts as the page, for anything that reads rather than looks.

    Grouped by what each fact is *about* -- the source commit, the image, this container -- so a
    reader can tell at a glance which of the three a field belongs to. Timestamps are ISO-8601
    with their offset, never the page's formatted strings, and durations are seconds rather than
    "3 min 12 s": a machine should not have to parse prose that translation is free to reword.

    Nothing here is worded for display, so the labels stay out of it. Translating the page can
    never rename a field this endpoint serves.
    """

    @staticmethod
    def _isoformat(value):
        return value.isoformat() if value else None

    def get(self, request, *args, **kwargs):  # noqa: ARG002
        facts = status_facts()
        pipeline = facts["pipeline"]
        storage = facts["storage"]

        return JsonResponse(
            {
                "environment": facts["environment"],
                "version": facts["version"],
                # Zero means the deployed commit is the tagged one; higher means it descends
                # from it. None means there is no tag to be ahead of.
                "commits_since_tag": facts["commits_since_tag"],
                "build": {
                    # The number is a string all the way from the build argument; a reader
                    # comparing builds wants to do it arithmetically.
                    "number": int(facts["build_number"]) if (facts["build_number"] or "").isdigit() else None,
                    "url": facts["build_url"],
                    "built_at": self._isoformat(facts["built_at"]),
                },
                "commit": {
                    "sha": facts["commit"],
                    "short": facts["commit_short"],
                    "url": facts["commit_url"],
                    "subject": facts["subject"],
                    "branch": facts["branch"],
                    "committed_at": self._isoformat(facts["committed_at"]),
                },
                "container": {
                    "id": facts["container_id"],
                    # Named for what it is rather than "deployed_at": a restart moves it with
                    # nothing having been released, and the page carries a footnote saying so
                    # that a JSON reader would never see.
                    "started_at": self._isoformat(facts["deployed_at"]),
                },
                "sentry": {
                    # None here means Sentry is not reporting at all, which is a different
                    # answer from "reporting under an unknown release" -- hence the flag.
                    "reporting": facts["sentry_release"] is not None,
                    "release": facts["sentry_release"],
                },
                "runtime": {entry["key"]: entry["value"] for entry in facts["runtime"]},
                "repository": {"name": facts["repo_name"], "url": facts["repo_url"]},
                "debug": facts["debug"],
                "uptime_seconds": facts["uptime_seconds"],
                # Megabytes, not the donut geometry the page draws from -- a reader wants the
                # measurement, not the arc it was turned into. The unit lives in the key because
                # a bare number leaves it to be guessed, and it is the same 1024-based megabyte
                # the page prints, so the two never disagree about the same disk.
                "storage": {
                    f"{key}_mb": (round(storage[key] / 1024**2, 1) if storage[key] is not None else None)
                    for key in ("disk_total", "disk_used", "disk_free", "database", "media")
                },
                # A list, so "nothing pending" is an empty one and "could not ask" is null.
                "pending_migrations": facts["migrations"],
                # Redacted identically to the page, and absent for the same reasons -- an
                # endpoint is the easier of the two to pipe somewhere it should not go, so it
                # never carries more than the page it mirrors.
                "environment_variables": facts["environment_variables"],
                "django_settings": facts["django_settings"],
                "pipeline": (
                    {
                        **{stage["key"] + "_seconds": stage["seconds"] for stage in pipeline["stages"]},
                        "total_seconds": pipeline["total_seconds"],
                    }
                    if pipeline
                    else None
                ),
            }
        )
