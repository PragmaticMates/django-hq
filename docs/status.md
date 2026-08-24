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
| `build-version` | `BUILD_VERSION` | `git describe --tags --abbrev=0`, or the file the version really lives in — see [When the version is not a tag](#when-the-version-is-not-a-tag) |
| `build-ahead` | `BUILD_AHEAD` | `git rev-list --count "$TAG"..HEAD` |
| `build-number` | `BUILD_NUMBER` | your CI's run counter, passed in as a build argument |
| `build-timestamp` | `BUILD_TIMESTAMP` | `date -u +%Y-%m-%dT%H:%M:%S%z` |
| — | `DEPLOYMENT_TIMESTAMP` | stamped by the entrypoint at container start |

Every one is optional. A missing fact renders as `—`; it never raises.

**The three timestamps must be ISO 8601.** `build-timestamp`, `build-commit-date` and
`DEPLOYMENT_TIMESTAMP` are parsed with `datetime.fromisoformat`, which takes what the commands
above emit — including a `Z` suffix and a `+0200`-style offset without the colon. Anything else
parses to nothing and is then indistinguishable from absent: a compact stamp like
`date +%Y%m%d%H%M%S` takes UPTIME, DEPLOYED and the whole commit → build → deploy bar off the page
at once, with no error anywhere to say why. A system check reports a value that is set but
unparseable, so this fails loudly rather than silently.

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

### When `.git` cannot go in the context

Copying `.git` is the simplest version, not the only one. It stops being reasonable when the
history is large — it is shipped to the daemon and lands in a layer on every build — or when a
project excludes `.git` from the context on purpose. A build tool that drives the build through
compose rather than a checkout has the same problem: `docker compose build` sees only the context.

Nothing in this contract requires the git commands to run *inside* the build. They can run wherever
the repository actually is — CI, or the machine invoking the build — and only the handful of
resulting strings need to cross into the image:

```dockerfile
ARG BUILD_HASH=""
ARG BUILD_SUBJECT=""
ARG BUILD_COMMIT_DATE=""
ARG BUILD_BRANCH=""
ARG BUILD_NUMBER=""
ARG BUILD_AHEAD=""

RUN mkdir /build \
 && printf '%s' "$BUILD_HASH"        > /build/build-hash \
 && printf '%s' "$BUILD_SUBJECT"     > /build/build-subject \
 && printf '%s' "$BUILD_COMMIT_DATE" > /build/build-commit-date \
 && printf '%s' "$BUILD_BRANCH"      > /build/build-branch \
 && printf '%s' "$BUILD_NUMBER"      > /build/build-number \
 && printf '%s' "$BUILD_AHEAD"       > /build/build-ahead \
 && date -u +%Y-%m-%dT%H:%M:%S%z     > /build/build-timestamp
```

`printf` rather than `echo` because a fact has to be able to be empty, and `echo ""` writes a
newline where nothing is what was meant.

The image no longer needs `git` at all, and the version can come from a file instead — see
[When the version is not a tag](#when-the-version-is-not-a-tag). What it costs is that a bare
`docker build` with no arguments produces empty facts and a page of em dashes: correct, but a
laptop build now says less than it did.

Put the git commands in one script rather than inline, because there is more than one caller —
a project usually has both a CI build and a build run by hand or by a deploy tool, and two copies
of `git log -1 --format=%s` are two copies free to disagree:

```sh
#!/bin/sh
# buildinfo.sh — prints one build fact. Empty when it cannot be read, never invented.
set -e
case "$1" in
    hash)        git rev-parse HEAD 2>/dev/null || true ;;
    branch)      git rev-parse --abbrev-ref HEAD 2>/dev/null || true ;;
    subject)     git log -1 --format=%s 2>/dev/null || true ;;
    commit-date) git log -1 --format=%cI 2>/dev/null || true ;;
    ahead)       (TAG=$(git describe --tags --abbrev=0 2>/dev/null) && git rev-list --count "$TAG..HEAD") 2>/dev/null || true ;;
    *)           echo "Unknown build fact: $1" >&2; exit 1 ;;
esac
```

Then call it from wherever the build starts. Straight `docker build`:

```sh
docker build \
  --build-arg BUILD_HASH="$(./buildinfo.sh hash)" \
  --build-arg BUILD_BRANCH="$(./buildinfo.sh branch)" \
  --build-arg BUILD_SUBJECT="$(./buildinfo.sh subject)" \
  --build-arg BUILD_COMMIT_DATE="$(./buildinfo.sh commit-date)" \
  --build-arg BUILD_AHEAD="$(./buildinfo.sh ahead)" \
  --build-arg BUILD_NUMBER="${CI_RUN_NUMBER:-}" \
  -t myapp:latest .
```

Through compose, where the args are declared in the file and read from the environment:

```yaml
# docker-compose.yml
build:
  args:
    BUILD_HASH: ${BUILD_HASH:-}
    BUILD_BRANCH: ${BUILD_BRANCH:-}
    BUILD_SUBJECT: ${BUILD_SUBJECT:-}
    BUILD_COMMIT_DATE: ${BUILD_COMMIT_DATE:-}
    BUILD_AHEAD: ${BUILD_AHEAD:-}
    BUILD_NUMBER: ${CI_RUN_NUMBER:-}
```

Compose interpolates those from the environment of whoever invoked it, so the caller has to export
them first — `export BUILD_HASH="$(./buildinfo.sh hash)"` and so on, in the same shell. A deploy
tool that shells out to `docker compose build` on your behalf leaves you no such shell; if it lets
you configure build arguments, give it `"$(./buildinfo.sh hash)"` as the *value* — its command goes
through a shell, so the substitution happens when it builds. Whatever the route, the facts are
computed where the repository is, and only the strings cross into the image.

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

**A `git describe` build needs a full clone.** A shallow clone hides older tags, and `git describe`
then silently degrades to nothing — the version disappears from the page with no error anywhere.
Bitbucket Pipelines needs `clone: depth: full`; GitHub Actions needs
`actions/checkout` with `fetch-depth: 0` and `fetch-tags: true`.

This is a rule about tags, not about builds. A project whose version comes from a file does not
need the history at all for the version — but `build-ahead` still counts commits, so the clone has
to be deep enough to reach whatever it counts from, or that one row goes quiet.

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

### When the version is not a tag

Not every project versions by tagging. Plenty keep the number in a file — `VERSION`,
`pyproject.toml`, `package.json` — and that file is then the source of truth the tag would
otherwise be. Nothing here insists on `git describe`: `build-version` is an ordinary file, and
whatever wrote it is what the page reports. Copy the real source in instead:

```dockerfile
COPY VERSION /build/build-version
```

That also needs no build argument, which makes it the one fact that survives a local build intact.

What it costs is `build-ahead`, whose whole meaning is *how far past the tag*. Either leave it
empty — the row shows `—`, and the version stands alone — or count from whatever commit the
version was cut in. A project that commits the bump with the version in the subject can find it:

```sh
release=$(git log -1 --format=%H --grep="^v$(cat VERSION)$")
[ -n "$release" ] && git rev-list --count "$release..HEAD"
```

Empty output is the right answer when that commit is out of reach, and the row disappears rather
than reporting a distance from something else.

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
