"""Build and deployment metadata for the running container.

The Dockerfile writes the facts about the image into ``/build`` at build time, and the entrypoint
exports them into the environment before Django boots. Nothing else knows where any of that came
from -- everything reads it through here, and gets ``None`` when a value is unavailable (running
from a virtualenv on a laptop, say). See ``docs/status.md`` for the contract.

**This module deliberately imports nothing from Django, and must not start.** A host project is
expected to call `version()` and `sentry_release()` from its *settings* module, to label an admin
header or a Sentry release -- and at that moment ``django.conf.settings`` is still being
constructed, so reaching it from here is circular. That is also why the build directory and the
environment prefix are configured through the environment rather than through a Django setting:
they have to be answerable before any setting exists.

Everything that needs settings -- URL shaping, redaction, the page itself -- lives elsewhere.
"""

from __future__ import annotations

import functools
import os
import re
from datetime import datetime
from pathlib import Path

# Where the Dockerfile wrote the build facts, and the prefix the entrypoint exported them under.
# Overridable through the environment because this module runs before Django settings exist;
# almost nobody needs to change them, and changing them means editing the Dockerfile too.
DEFAULT_BUILD_DIR = "/build"
DEFAULT_ENV_PREFIX = "BUILD_"


def build_dir() -> Path:
    """Directory the build facts were written to."""
    return Path(os.environ.get("HQ_BUILD_DIR", DEFAULT_BUILD_DIR))


def env_prefix() -> str:
    """Prefix the entrypoint exported the build facts under."""
    return os.environ.get("HQ_BUILD_ENV_PREFIX", DEFAULT_ENV_PREFIX)


# Every fact this module can answer, as ``attribute: filename``. The environment variable is the
# prefix plus the upper-cased attribute, so the three names can never drift apart.
FACT_FILES = {
    "hash": "build-hash",
    "subject": "build-subject",
    "commit_date": "build-commit-date",
    "branch": "build-branch",
    "version": "build-version",
    "number": "build-number",
    "ahead": "build-ahead",
    "timestamp": "build-timestamp",
}

_ISO_OFFSET = re.compile(r"([+-]\d{2})(\d{2})$")


def _read(fact: str) -> str | None:
    """Read one build fact, preferring the environment over the file it came from.

    The file is not a redundant fallback. A container that runs a scheduler directly rather than
    through the entrypoint has the ``/build`` files but none of the exports, and must still be
    able to say which build it is.
    """
    value = os.environ.get(f"{env_prefix()}{fact.upper()}")

    if not value:
        try:
            value = (build_dir() / FACT_FILES[fact]).read_text()
        except OSError:
            return None

    return value.strip() or None


def _parsed(value: str | None) -> datetime | None:
    """Parse a timestamp written by whatever produced the image.

    Two shapes need normalising before `datetime.fromisoformat` will take them on every supported
    Python: ``date +%z`` emits an offset without a colon (``+0200``), and a UTC timestamp may end
    in ``Z``. Both are what the documented Dockerfile snippet produces, so neither is exotic.
    """
    if not value:
        return None

    text = value.strip()

    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"

    text = _ISO_OFFSET.sub(r"\1:\2", text)

    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


@functools.cache
def commit() -> str | None:
    """Full SHA of the commit this image was built from."""
    return _read("hash")


@functools.cache
def commit_short() -> str | None:
    """The same commit, abbreviated the way git and the forges display it."""
    full = commit()
    return full[:7] if full else None


@functools.cache
def version() -> str | None:
    """The version this image is: the nearest tag behind it, and nothing else.

    The tag is the single source of truth. There is deliberately no literal to fall back to,
    because a second copy is a copy free to drift -- so this is ``None`` until the first tag
    exists, and every caller should show the absence rather than invent a number.

    The documented snippet uses ``git describe --tags --abbrev=0``. The ``--abbrev=0`` is what
    keeps this a version rather than an identifier: bare ``git describe`` answers
    ``v1.2.0-12-g08fba5b``, which is a version with a commit stapled to it. Saying *which* build
    is running is the job of `commit()` and `build_number()`. The cost is that every commit
    between two tags reports the same version, which is the honest reading of what a version is.
    """
    return _read("version")


@functools.cache
def build_number() -> str | None:
    """The CI run that produced this image, passed in as a build argument.

    Docker has no build counter to ask -- images are content-addressed, and nothing in the engine
    or the registry numbers them -- so the number can only come from whoever ran the build.
    ``None`` on a local build, because a laptop build genuinely has no number.

    Note it counts *pipeline runs*, not images: a run that skipped the build step by a changeset
    condition still consumed a number. What it buys is a number you can open rather than an
    ordinal you can only look at.
    """
    return _read("number")


@functools.cache
def commits_since_tag() -> int | None:
    """How far this commit sits past the tag `version()` names, or ``None`` with no tag at all.

    This is the half ``git describe`` carries that ``--abbrev=0`` throws away. Dropping it keeps
    the version a version -- but on its own the version then reads as "this *is* v1.0.0" when it
    may be thirty commits later. Zero says the deployed commit is exactly the tagged one.
    """
    value = _read("ahead")

    try:
        return int(value) if value else None
    except ValueError:
        return None


@functools.cache
def container_id() -> str | None:
    """Short id of the container serving this request, or ``None`` outside a container.

    Docker sets the hostname to the container's short id unless compose overrides it. During a
    blue-green swap two containers are briefly up, and this is the only thing that says which of
    them answered.

    The ``/.dockerenv`` guard is the point of the function: without it, running from a virtualenv
    on a laptop would hand back the laptop's own hostname and present it as a container id.
    """
    if not Path("/.dockerenv").exists():
        return None

    try:
        return Path("/etc/hostname").read_text().strip() or None
    except OSError:
        return None


@functools.cache
def _os_field(field: str) -> str | None:
    try:
        content = Path("/etc/os-release").read_text()
    except OSError:
        return None

    for line in content.splitlines():
        key, _, value = line.partition("=")
        if key == field:
            return value.strip().strip('"') or None

    return None


def os_release() -> str | None:
    """Distribution inside the image, e.g. ``Debian GNU/Linux 12 (bookworm)``."""
    return _os_field("PRETTY_NAME")


def os_id() -> str | None:
    """The same distribution as a slug (``debian``), which is how its logo is keyed.

    Read rather than hardcoded so the mark can never contradict the name beside it: swap the base
    image for Alpine and this answers ``alpine``, there is no logo under that key, and the row
    falls back to a generic icon instead of flying a Debian swirl over an Alpine system.
    """
    return _os_field("ID")


def sentry_release(package: str) -> str | None:
    """Sentry's ``package@version+build``, carrying whichever parts actually exist.

    The commit is the half that moves every deploy; without it every release looks identical to
    Sentry and "first seen in release" says nothing. Returns ``None`` when neither a version nor
    a commit is known, so a caller can leave the release unset rather than pass a bare package
    name that would lump every deploy together.

    The package name is an argument rather than a constant because this module has no idea what
    application it is reporting on.
    """
    parts = [part for part in (version(), commit_short()) if part]
    return f"{package}@" + "+".join(parts) if parts else None


def build_info() -> dict:
    """Every raw fact about the image, with no URLs and no formatting.

    URL shaping needs to know which forge the project lives on, which is a Django setting, which
    this module cannot reach -- see ``links.py``.
    """
    return {
        "commit": commit(),
        "commit_short": commit_short(),
        "subject": _read("subject"),
        "committed_at": _parsed(_read("commit_date")),
        "branch": _read("branch"),
        "version": version(),
        "build_number": build_number(),
        "commits_since_tag": commits_since_tag(),
        "container_id": container_id(),
        "built_at": _parsed(_read("timestamp")),
        # Environment only, with no file behind it: the entrypoint stamps this when the container
        # comes up. That is what makes it the deploy time, and equally why it means "running
        # since" rather than "released at" -- a bare restart moves it too.
        "deployed_at": _parsed(os.environ.get("DEPLOYMENT_TIMESTAMP")),
        "os_release": os_release(),
        "os_id": os_id(),
    }


# The facts that go through `_parsed`, as ``environment variable: raw value getter``. Named here
# rather than at the call site so the check below cannot fall out of step with `build_info`.
TIMESTAMP_FACTS = {
    "TIMESTAMP": lambda: _read("timestamp"),
    "COMMIT_DATE": lambda: _read("commit_date"),
}


def unparseable_timestamps() -> list[str]:
    """Names of the timestamps that are set but cannot be read as one.

    A timestamp in a shape `datetime.fromisoformat` will not take is indistinguishable from a
    missing one by the time the page renders: both are `None`, both draw an em dash. Worse, an
    unparseable ``DEPLOYMENT_TIMESTAMP`` also takes the uptime and the whole pipeline bar with it,
    which reads as "this project does not report those" rather than as a mistake. So this exists to
    be reported by a system check -- it is the difference between a typo that is loud at startup
    and one that quietly subtracts three rows from a page nobody is comparing against anything.

    Names, not values: what is wrong with a bad timestamp is the timestamp, and the caller can
    print it without this deciding how.
    """
    broken = [
        f"{env_prefix()}{name}"
        for name, read in TIMESTAMP_FACTS.items()
        if (value := read()) and _parsed(value) is None
    ]

    # Environment only, and never prefixed -- the entrypoint stamps it under its own name.
    deployment = os.environ.get("DEPLOYMENT_TIMESTAMP")

    if deployment and _parsed(deployment) is None:
        broken.append("DEPLOYMENT_TIMESTAMP")

    return broken


def reset() -> None:
    """Forget every cached answer.

    The facts cannot change while a process lives, so caching them is free -- except in tests,
    which vary ``BUILD_DIR`` and the environment between cases and would otherwise all see
    whatever the first one happened to read.
    """
    for value in globals().values():
        if hasattr(value, "cache_clear"):
            value.cache_clear()
