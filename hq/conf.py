"""Resolution of the ``HQ`` settings dict.

Everything is optional. A project that adds ``"hq"`` to ``INSTALLED_APPS`` and mounts the URLs
gets a working console; the settings only fill in the facts the console cannot discover on its
own -- which forge the code lives on, which page to link back to, whether the operator wants the
settings dump on screen.
"""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.templatetags.static import static
from django.urls import NoReverseMatch, reverse
from django.utils.module_loading import import_string

# The typography the console is drawn in. A stylesheet, not a script -- but still a request to a
# third party, so it is one setting away from being switched off for an offline deployment, a
# strict CSP, or a project that would rather not talk to Google.
GOOGLE_FONTS = (
    "https://fonts.googleapis.com/css2"
    "?family=Bebas+Neue"
    "&family=JetBrains+Mono:wght@400;500;600;700"
    "&family=Inter:wght@300;400;500;600;700"
    "&display=swap"
)

DEFAULTS = {
    # callable(user) -> bool, as a dotted path. None means superuser-only.
    "ACCESS_TEST": None,
    "SITE_NAME": None,
    "HOME_URL": None,
    "FAVICON": None,
    "EXTRA_CSS": [],
    "FONTS_URL": GOOGLE_FONTS,
    "MODULES": ["hq.modules.status.module.StatusModule"],
    "STATUS": {
        "REPO_URL": None,
        "PROVIDER": None,
        "COMMIT_URL_FORMAT": None,
        "BUILD_URL_FORMAT": None,
        "RELEASE_PACKAGE": None,
        "ENVIRONMENT": None,
        "DISK_PATH": None,
        "MEASURE_DIRECTORY": True,
        "DIRECTORY_FILE_BUDGET": 5000,
        # Off by default. A full settings and environment dump is a considered choice in a
        # private project, not something a library should turn on in someone else's.
        "SHOW_SETTINGS": False,
        "SHOW_ENVIRONMENT": False,
    },
}


def _configured() -> dict:
    return getattr(settings, "HQ", None) or {}


def get(key: str):
    """One console-level setting, falling back to its default."""
    return _configured().get(key, DEFAULTS[key])


def module_setting(module: str, key: str):
    """One module-level setting, e.g. ``module_setting("STATUS", "REPO_URL")``.

    Merged one level deep, so a project naming a single key still gets the other defaults.
    """
    defaults = DEFAULTS.get(module, {})
    configured = _configured().get(module) or {}
    return configured.get(key, defaults.get(key))


def status(key: str):
    """Shorthand for the status module's own settings."""
    return module_setting("STATUS", key)


def static_url(path: str | None) -> str | None:
    """Resolve a static path to a URL, or ``None`` if it is not in the manifest.

    Under ``ManifestStaticFilesStorage`` an unknown path raises ``ValueError``. Doing this in
    Python rather than with ``{% static %}`` on a template variable is what keeps a missing
    favicon from being a production-only 500 on a page somebody opened *because* production was
    already unhappy.
    """
    if not path:
        return None

    try:
        return static(path)
    except ValueError:
        return None


def home_url() -> str | None:
    """Where the brand mark links back to.

    Accepts a URL name or a literal path, because a library cannot know which the project has.
    ``None`` leaves the brand mark an inert ``<span>``, which the stylesheet already handles.
    """
    value = get("HOME_URL")

    if not value:
        return None

    try:
        return reverse(value)
    except NoReverseMatch:
        return value


def extra_css() -> list[str]:
    """Project stylesheets to append after the console's own."""
    return [url for url in (static_url(path) for path in get("EXTRA_CSS") or []) if url]


def _superuser_only(user) -> bool:
    return bool(user and user.is_authenticated and user.is_superuser)


def access_test():
    """The predicate deciding who may read the console.

    Superuser-only unless the project says otherwise. This is the one setting worth getting
    wrong loudly rather than quietly, so a bad dotted path raises instead of falling back to the
    default -- a typo here would silently widen access.
    """
    dotted = get("ACCESS_TEST")

    if not dotted:
        return _superuser_only

    if callable(dotted):
        return dotted

    try:
        return import_string(dotted)
    except ImportError as exc:
        raise ImproperlyConfigured(f"HQ['ACCESS_TEST'] could not be imported: {dotted}") from exc
