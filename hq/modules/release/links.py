"""Turning build facts into links to the forge the project lives on.

Kept apart from ``buildinfo`` because a URL is the one thing about a build that cannot be read
off the image: the same commit SHA points at three different paths depending on who is hosting
it, and knowing which is a Django setting -- which ``buildinfo`` is forbidden to reach.

Every function here is pure. The settings are resolved in ``facts.py`` and passed in.
"""

from __future__ import annotations

from urllib.parse import urlsplit

# ``{repo}`` is the repository URL with any trailing slash removed; ``{sha}`` the full commit
# hash; ``{number}`` the CI run. A provider that names its paths differently is served by the
# COMMIT_URL_FORMAT / BUILD_URL_FORMAT settings rather than by an entry here.
PROVIDERS = {
    "bitbucket": {
        "commit": "{repo}/commits/{sha}",
        "build": "{repo}/pipelines/results/{number}",
    },
    "github": {
        "commit": "{repo}/commit/{sha}",
        "build": "{repo}/actions/runs/{number}",
    },
    "gitlab": {
        "commit": "{repo}/-/commit/{sha}",
        "build": "{repo}/-/pipelines/{number}",
    },
}

# Matched against the host, longest first, so ``bitbucket.example.com`` resolves the same way
# ``bitbucket.org`` does. Self-hosted GitLab under an unrelated domain will not be recognised,
# which is what PROVIDER is for.
_HOST_HINTS = ("bitbucket", "github", "gitlab")


def detect_provider(repo_url: str | None) -> str | None:
    """Guess the forge from the repository URL's host, or ``None`` if it is not recognisable."""
    if not repo_url:
        return None

    host = urlsplit(repo_url).netloc.lower()

    for hint in _HOST_HINTS:
        if hint in host:
            return hint

    return None


def repo_name(repo_url: str | None) -> str | None:
    """``workspace/repository``, taken from the URL rather than written out a second time."""
    if not repo_url:
        return None

    parts = [part for part in urlsplit(repo_url).path.split("/") if part]

    if not parts:
        return None

    # Strip the .git a clone URL carries and the trailing empty segment a browser URL may.
    parts[-1] = parts[-1].removesuffix(".git")
    return "/".join(parts[-2:])


def _formats(
    provider: str | None, commit_format: str | None, build_format: str | None
) -> tuple[str | None, str | None]:
    known = PROVIDERS.get(provider or "", {})
    return commit_format or known.get("commit"), build_format or known.get("build")


def commit_url(
    repo_url: str | None,
    sha: str | None,
    provider: str | None = None,
    commit_format: str | None = None,
) -> str | None:
    """Link to the commit this image was built from, or ``None`` if it cannot be built."""
    fmt, _ = _formats(provider, commit_format, None)

    if not (repo_url and sha and fmt):
        return None

    return fmt.format(repo=repo_url.rstrip("/"), sha=sha)


def build_url(
    repo_url: str | None,
    number: str | None,
    provider: str | None = None,
    build_format: str | None = None,
) -> str | None:
    """Link to the CI run whose log explains how this image came to be.

    A number you can open, rather than an ordinal you can only look at.
    """
    _, fmt = _formats(provider, None, build_format)

    if not (repo_url and number and fmt):
        return None

    return fmt.format(repo=repo_url.rstrip("/"), number=number)
