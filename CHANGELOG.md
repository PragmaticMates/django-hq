# Changelog

## 0.1.0 (unreleased)

First release. Extracted from the deployment status page of the `portfolio` project.

- Console shell at `/hq/` with a small module registry; the status page is the first module.
- Status page and matching JSON endpoint, reading the same `status_facts()` so they cannot drift.
- Build facts read from `/build` or `BUILD_*`, documented as a contract in `docs/status.md`.
- Commit and build links shaped per forge: Bitbucket, GitHub and GitLab, detected from the
  repository URL host, with format overrides for anything else.
- Superuser-only by default, overridable with `HQ["ACCESS_TEST"]`.

Changes made while extracting, each fixing something latent in the original:

- Timestamps without a colon in the offset (`+0000`, as `date +%z` writes) and `Z` suffixes are
  normalised; a naive build timestamp is reconciled with `USE_TZ` instead of raising `TypeError`
  when uptime is computed.
- Database queries are gated on `connection.vendor`; SQLite and MySQL degrade to a missing row
  rather than logging a warning on every request.
- The favicon and extra stylesheets are resolved in Python, so a path missing from the manifest
  under `ManifestStaticFilesStorage` no longer raises on render.
- The JSON endpoint returns 403 rather than redirecting a script into an HTML login page.
- Secret fingerprints use `salted_hmac` keyed off `SECRET_KEY`, with the algorithm pinned, rather
  than a bare SHA-256 digest reproducible by anyone who guesses the input.
- The media walk has a file budget and declines to answer past it.
- Icons are vendored inline; the page loads no external JavaScript.
- Links are reversed from the request, so the console works under any mount point or namespace.
- The settings and environment dumps are opt-in.
