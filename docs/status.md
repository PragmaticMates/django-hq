# The `/build` contract

The status page reports facts about the image it is running from. Nothing in a running container
knows them: the git history is not in the image, the registry does not number builds, and the
process has no idea when it was started until something tells it. So the build writes them down,
and the entrypoint hands them over.

This is the one part a package can only describe, because it lives in your Dockerfile.

## The facts

Each fact is a file in `/build`, and the same value exported as `BUILD_<NAME>`.

| File | Environment variable | Produced by |
|---|---|---|
| `build-hash` | `BUILD_HASH` | `git rev-parse HEAD` |
| `build-subject` | `BUILD_SUBJECT` | `git log -1 --format=%s` |
| `build-commit-date` | `BUILD_COMMIT_DATE` | `git log -1 --format=%cI` |
| `build-branch` | `BUILD_BRANCH` | `git rev-parse --abbrev-ref HEAD` |
| `build-version` | `BUILD_VERSION` | `git describe --tags --abbrev=0` |
| `build-ahead` | `BUILD_AHEAD` | `git rev-list --count "$TAG"..HEAD` |
| `build-number` | `BUILD_NUMBER` | your CI's run counter, passed in as a build argument |
| `build-timestamp` | `BUILD_TIMESTAMP` | `date -u +%Y-%m-%dT%H:%M:%S%z` |
| — | `DEPLOYMENT_TIMESTAMP` | stamped by the entrypoint at container start |

Every one is optional. A missing fact renders as `—`; it never raises.

**Why both a file and a variable.** They are not redundant. A container that runs a scheduler
directly — supercronic, cron, a worker entrypoint — never goes through the start script, so it has
the files but none of the exports. `buildinfo` prefers the environment and falls back to the file,
which is what lets every container in a deployment answer the same question.

**Why `DEPLOYMENT_TIMESTAMP` has no file.** Because it is not a property of the image. The
entrypoint stamps it when the container comes up, which is what makes it the deploy time — and
equally why the page labels it *container start*: a restart or a reboot moves it with nothing
having been released.

## Dockerfile

Put this block **last**. Its `date` changes on every build, so no layer after it can ever be
reused from the registry cache.

```dockerfile
ARG BUILD_NUMBER=""
ARG OCI_REVISION=""
ARG OCI_VERSION=""

RUN mkdir /build
COPY .git /build/.git
WORKDIR /build
RUN git config --global --add safe.directory /build \
 && date -u +%Y-%m-%dT%H:%M:%S%z                        > /build/build-timestamp \
 && git rev-parse HEAD                                  > /build/build-hash \
 && git log -1 --format=%s                              > /build/build-subject \
 && git log -1 --format=%cI                             > /build/build-commit-date \
 && (git rev-parse --abbrev-ref HEAD || echo unknown)    > /build/build-branch \
 && (git describe --tags --abbrev=0 2>/dev/null || true) > /build/build-version \
 && echo "$BUILD_NUMBER"                                > /build/build-number \
 && (TAG=$(git describe --tags --abbrev=0 2>/dev/null) && git rev-list --count "$TAG"..HEAD || true) \
                                                        > /build/build-ahead

# The same facts as OCI labels, readable from outside with `docker inspect`. Duplicated
# deliberately: when the app is down there is nobody left to serve the status page, and this is
# the only way left to ask what is deployed.
LABEL org.opencontainers.image.revision="${OCI_REVISION}" \
      org.opencontainers.image.version="${OCI_VERSION}"
```

Note it needs `.git` inside the build context.

## Entrypoint

```sh
build_info() { cat "/build/$1" 2>/dev/null || true; }

export BUILD_TIMESTAMP="$(build_info build-timestamp)"
export BUILD_HASH="$(build_info build-hash)"
export BUILD_SUBJECT="$(build_info build-subject)"
export BUILD_COMMIT_DATE="$(build_info build-commit-date)"
export BUILD_BRANCH="$(build_info build-branch)"
export BUILD_VERSION="$(build_info build-version)"
export BUILD_NUMBER="$(build_info build-number)"
export BUILD_AHEAD="$(build_info build-ahead)"

export DEPLOYMENT_TIMESTAMP=$(date +%FT%T%z)
```

## CI

The build number is your CI's, not git's and not Docker's. Docker has no build counter to ask —
images are content-addressed, and nothing in the engine or the registry numbers them — so it can
only come from whoever ran the build. Pass it as a build argument:

```yaml
# docker-compose.yml
build:
  args:
    BUILD_NUMBER: ${CI_RUN_NUMBER:-}
    OCI_REVISION: ${CI_COMMIT:-}
    OCI_VERSION: ${OCI_VERSION:-}
```

**Your CI must do a full clone.** A shallow clone hides older tags, and `git describe` then
silently degrades to nothing — the version disappears from the page with no error anywhere.
Bitbucket Pipelines needs `clone: depth: full`; GitHub Actions needs
`actions/checkout` with `fetch-depth: 0` and `fetch-tags: true`.

### Two overrides for unusual layouts

Both are environment variables, not Django settings, because `buildinfo` has to answer before
Django settings exist:

- `HQ_BUILD_DIR` — where the facts were written. Default `/build`.
- `HQ_BUILD_ENV_PREFIX` — the prefix the entrypoint exported them under. Default `BUILD_`.

## On versions

`--abbrev=0` is what keeps `build-version` a version rather than an identifier. Bare
`git describe` answers `v1.2.0-12-g08fba5b` — a version with a commit stapled to it, and the same
SHA then appears twice in a Sentry release. Saying *which* build is running is the job of the
commit and the build number, both shown beside the version.

Every commit between two tags therefore reports the same version, which is the honest reading of
what a version is. `build-ahead` carries the half that was dropped: `0` means the deployed commit
is exactly the tagged one, higher means it descends from it.

Deliberately not `git describe --always`, which answers with a bare commit SHA — not a version,
and only a repeat of what the commit already says.

With no tag in the repository yet, `version()` is `None` and the page shows `—`. Creating the
first tag is all it takes to populate it.

## Using the facts elsewhere

```python
# settings.py
from hq.modules.release.buildinfo import sentry_release, version

sentry_sdk.init(dsn=..., release=sentry_release("widget"))
```

This is why `buildinfo` imports nothing from Django: at the moment a settings module runs,
`django.conf.settings` is still being constructed, and reaching it would be circular. Import
`buildinfo` from settings freely — but never `hq.conf`, `hq.registry` or anything else in the
package.
