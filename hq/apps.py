"""Application configuration and the checks that keep misconfiguration loud."""

from __future__ import annotations

from django.apps import AppConfig
from django.core.checks import Error, Warning, register


class HQConfig(AppConfig):
    name = "hq"
    label = "hq"
    verbose_name = "HQ"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        register(check_configuration)


def check_configuration(app_configs, **kwargs):  # noqa: ARG001
    """Catch at startup the two mistakes that would otherwise surface as a rendering error."""
    from django.apps import apps

    from hq import conf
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
                hint="Leave HQ['MODULES'] unset for the default, or list the modules you want.",
                id="hq.W001",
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
