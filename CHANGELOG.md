# Changelog

## 0.2.1 (unreleased)

### Added

- A system check (`hq.W003`) for a timestamp that is set but cannot be parsed. Until now a
  `DEPLOYMENT_TIMESTAMP` in the wrong shape was indistinguishable from a missing one: the uptime,
  the deploy time and the whole commit → build → deploy bar left the page with nothing anywhere
  saying why. `buildinfo.unparseable_timestamps()` is what it reports.

### Documentation

- **A version that is not a git tag.** `build-version` is an ordinary file, and a project that
  keeps its number in `VERSION` or `pyproject.toml` writes that in instead — which the contract
  never said, having only ever offered "create the first tag". Also what it costs `build-ahead`,
  and how to count that from a release commit instead.
- **When `.git` cannot go in the build context.** The documented Dockerfile block copies `.git`,
  which is unreasonable for a large history and impossible where the context excludes it. The git
  commands can run outside the build and pass the facts in as arguments; that variant now sits
  beside the original, with the script that derives the facts and worked examples of passing them
  from `docker build`, from compose, and from a deploy tool that owns the compose invocation.
- The full-clone rule is about tags, not about builds — a file-based version does not need the
  history, though `build-ahead` still needs to reach what it counts from.
- The three timestamps must be ISO 8601, and what it looks like when one is not.
- `RELEASE_PACKAGE` does not fill the Release tile — the live Sentry client does — and `ENVIRONMENT`
  takes a callable, which is how a project spelling that setting differently points at its own name.

## 0.2.0 (unreleased)

**Modules become panels on one page.** In 0.1.0 a module owned a URL and rendered its own screen,
which meant one enormous module and an overview page that existed only to list it. A module now
contributes a template fragment, a fragment of the JSON document and optionally a few tiles, and
`HQ["MODULES"]` decides **which panels appear and in what order**.

The status page is split into six: `release`, `runtime`, `migrations`, `storage`,
`environment_variables`, `django_settings`. The page renders the same as it did — this is a
recomposition, not a redesign.

A module that is not listed is **never computed**. Previously the settings walk and the media
directory walk happened on every page load whether or not anyone wanted them.

### Breaking

- `/hq/status/` → `/hq/`, and `/hq/status/json/` → `/hq/json/`.
- `/hq/json/` is restructured: each module's data sits under its own slug, beside the console's
  own `environment` key. Every fact from 0.1.0 survives, under a new path.
- `HQ["STATUS"]` is gone. Settings nest under the slug of the module that owns them:
  `HQ["RELEASE"]["REPO_URL"]`, `HQ["STORAGE"]["DISK_PATH"]`. A system check reports the old key
  rather than ignoring it silently.
- `SHOW_SETTINGS` / `SHOW_ENVIRONMENT` are gone. List `EnvironmentModule` / `SettingsModule` in
  `HQ["MODULES"]` instead — neither is in the default list, so the safe default is unchanged.
- `HQModule.get_urls()` is gone; `get_panel()`, `get_json()` and `width` replace it.
- `hq.modules.status.buildinfo` → `hq.modules.release.buildinfo`. Projects importing `version()`
  or `sentry_release()` from a settings module must update the path.
- Templates moved from `hq/status/*` to `hq/panels/*`; `status.css` → `panels.css`,
  `status.js` → `console.js`.

### Added

- `HQ["TITLE"]` names the console in the heading and page title (default `"Console"`).
- `width = "half"` puts a panel in half the grid, so two consecutive half-width panels pair up.
  Runtime and Migrations use it, which is what the old hard-coded `.hq-pair` did.
- Collectors are memoised per request, so a module asked for tiles, a panel and JSON in the same
  request reads the disk and the database once.
- The registry rejects a slug that collides with a console-level JSON key, and an unknown width.
- The module cache is dropped when `HQ` changes, so `override_settings` works without a fixture.

## 0.1.0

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
