"""Application configuration and the checks that keep misconfiguration loud."""

from __future__ import annotations

from django.apps import AppConfig
from django.core.checks import Error, Warning, register
from django.core.signals import setting_changed
from django.dispatch import receiver


class HQConfig(AppConfig):
    name = "hq"
    label = "hq"
    verbose_name = "HQ"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        register(check_configuration)


@receiver(setting_changed)
def forget_modules(sender, setting, **kwargs):
    """Drop the loaded modules when ``HQ`` changes.

    The module list cannot change while a process serves requests, so it is cached -- but
    ``override_settings`` does change it, and without this a test (or a project doing the same
    thing in a management command) would keep whatever list happened to be read first. Making
    the cache honest here is better than making every caller remember to clear it.
    """
    if setting == "HQ":
        from hq.registry import reset

        reset()


def check_configuration(app_configs, **kwargs):
    """Catch at startup the misconfigurations that would otherwise surface as a blank panel."""
    from django.apps import apps
    from django.conf import settings

    from hq import conf
    from hq.modules.release import buildinfo
    from hq.registry import modules

    errors = []

    if not apps.is_installed("django.contrib.humanize"):
        errors.append(
            Error(
                "django.contrib.humanize is not installed.",
                hint="The console renders relative timestamps with `naturaltime`. "
                'Add "django.contrib.humanize" to INSTALLED_APPS.',
                id="hq.E001",
            )
        )

    try:
        loaded = modules()
    except Exception as exc:  # noqa: BLE001 - reported rather than raised, so `check` lists it
        errors.append(Error(f"HQ['MODULES'] could not be loaded: {exc}", id="hq.E002"))
        loaded = []

    if not loaded:
        errors.append(
            Warning(
                "HQ has no modules configured, so the console has nothing to show.",
                hint="Leave HQ['MODULES'] unset for the default, or list the panels you want.",
                id="hq.W001",
            )
        )

    for key in ("STATUS",):
        if key in (getattr(settings, "HQ", None) or {}):
            errors.append(
                Warning(
                    f"HQ['{key}'] is no longer read.",
                    hint="Settings moved under the slug of the module that owns them: REPO_URL and "
                    "RELEASE_PACKAGE under HQ['RELEASE'], DISK_PATH under HQ['STORAGE']. "
                    "SHOW_SETTINGS / SHOW_ENVIRONMENT are gone -- list the environment_variables "
                    "and django_settings modules in HQ['MODULES'] instead.",
                    id="hq.W002",
                )
            )

    broken = buildinfo.unparseable_timestamps()

    if broken:
        errors.append(
            Warning(
                f"{', '.join(broken)} cannot be read as a timestamp.",
                hint="They are parsed with datetime.fromisoformat, so they must be ISO 8601 -- "
                "`date -u +%Y-%m-%dT%H:%M:%S%z` for the build, `date +%FT%T%z` for the deployment. "
                "A value it cannot parse is treated as absent, which takes the timestamp, the "
                "uptime and the commit-to-deploy bar off the console with nothing to say why.",
                id="hq.W003",
            )
        )

    if conf.get("ACCESS_TEST") is None and not apps.is_installed("django.contrib.auth"):
        errors.append(
            Error(
                "The default HQ access test needs django.contrib.auth.",
                hint="Install django.contrib.auth, or set HQ['ACCESS_TEST'] to your own predicate.",
                id="hq.E003",
            )
        )

    return errors
