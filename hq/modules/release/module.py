"""Registration of the release module."""

from __future__ import annotations

from django.utils.translation import gettext_lazy as _

from hq.modules.release.facts import release_facts
from hq.registry import HQModule


class ReleaseModule(HQModule):
    """Which commit is live, what it was built from, and when it went out."""

    slug = "release"
    label = _("Deployment")
    icon = "git-commit-horizontal"

    def get_tiles(self, request):
        facts = release_facts(request)

        return [
            {
                "label": _("Repository"),
                "value": facts["repo_name"],
                "url": facts["repo_url"],
                "modifier": "violet",
                "small": True,
            },
            {"label": _("Branch"), "value": facts["branch"], "modifier": "gold"},
            {"label": _("Version"), "value": facts["version"], "modifier": ""},
            # The number is the CI run, so it is worth a click: it opens the log of the build
            # that produced this image. A local build has no run behind it, and the tile shows
            # the absence rather than borrowing an ordinal from somewhere else.
            {
                "label": _("Build"),
                "value": f"#{facts['build_number']}" if facts["build_number"] else None,
                "url": facts["build_url"],
                "modifier": "accent",
                "mono": True,
            },
            # The string Sentry files events under, so a stack trace and this page can be
            # matched to each other. Empty exactly when Sentry is not reporting at all.
            {"label": _("Release"), "value": facts["sentry_release"], "modifier": "teal", "small": True, "mono": True},
        ]

    def get_panel(self, request):
        return {"template": "hq/panels/release.html", "context": release_facts(request)}

    def get_json(self, request):
        facts = release_facts(request)
        pipeline = facts["pipeline"]

        def iso(value):
            return value.isoformat() if value else None

        return {
            "version": facts["version"],
            # Zero means the deployed commit is the tagged one; higher means it descends from it.
            # None means there is no tag to be ahead of.
            "commits_since_tag": facts["commits_since_tag"],
            "build": {
                # The number is a string all the way from the build argument; a reader comparing
                # builds wants to do it arithmetically.
                "number": int(facts["build_number"]) if (facts["build_number"] or "").isdigit() else None,
                "url": facts["build_url"],
                "built_at": iso(facts["built_at"]),
            },
            "commit": {
                "sha": facts["commit"],
                "short": facts["commit_short"],
                "url": facts["commit_url"],
                "subject": facts["subject"],
                "branch": facts["branch"],
                "committed_at": iso(facts["committed_at"]),
            },
            "repository": {"name": facts["repo_name"], "url": facts["repo_url"]},
            "sentry": {
                # None here means Sentry is not reporting at all, which is a different answer
                # from "reporting under an unknown release" -- hence the flag.
                "reporting": facts["sentry_release"] is not None,
                "release": facts["sentry_release"],
            },
            "deployed_at": iso(facts["deployed_at"]),
            "pipeline": (
                {
                    **{stage["key"] + "_seconds": stage["seconds"] for stage in pipeline["stages"]},
                    "total_seconds": pipeline["total_seconds"],
                }
                if pipeline
                else None
            ),
        }
