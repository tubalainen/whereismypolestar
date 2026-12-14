# CI/CD: publishing and security scanning

Added by the `production` add-on (see its `ADDON.md`). Which workflows a project keeps:

| Project | `docker-publish.yml` | `security-scan.yml` |
|---|---|---|
| Web app / API (Docker) | **Required** | **Required**, all jobs |
| Other app (CLI, desktop, service, ...) | No | **Required**, without `container-image` |
| Library, script, docs-only | No | Ask the user |

## Docker images on GHCR

- Web apps and APIs publish their image to `ghcr.io/<owner>/<repo>` (lowercase).
- Push to `main` → `:latest` and `:sha-<short>`. Release tag `vX.Y.Z` → `:X.Y.Z` and `:X.Y`.
  So a release made with `/release` always produces a versioned image. `:latest` only
  follows `main` (`flavor: latest=false` in the workflow).
- Never publish from pull requests. Never push images by hand.
- Images from private repos are private packages; from public repos, make the package
  public only if the user asks (GitHub → Packages → settings).
- If the image has more than one service (e.g. a separate frontend), add one
  build/push step per Dockerfile with its own image name `ghcr.io/<owner>/<repo>-<service>`.

## Daily security scan

- Runs every day (and on PRs that touch dependencies or workflows):
  - `dependencies`: grype on the repo's lockfiles; add the stack's own auditor
    (pip-audit, npm audit, ...) where the template says so.
  - `workflows`: zizmor on `.github/workflows/`.
  - `container-image` (Docker only): grype on the image built from `main` and on the
    published `:latest`.
- Fails on **high or critical** vulnerabilities **that have a fix**.
- A failing scheduled run opens or updates one issue labelled `security-scan`; the first
  clean run closes it. Treat that issue like a `bug`: fix it with `/task`, release a patch.
- Third-party images the stack runs (databases, proxies) may be added to the
  `container-image` matrix as report-only (no `--fail-on`): the fix is upstream's.
- If a job is removed, remove it from the `report` job's `needs` too.

## Rules for all workflows

- Pin every action to a commit SHA with the version in a comment:
  `uses: actions/checkout@<sha> # v7.0.1`. Look up the SHA with
  `gh api repos/<owner>/<action>/commits/<tag> --jq .sha`. Dependabot keeps them current.
- `permissions: contents: read` at the top; grant more per job only where needed.
- `actions/checkout` with `persist-credentials: false`.
- Never put `${{ ... }}` expressions from untrusted input (PR titles, branch names, issue
  text) directly in `run:`; pass them through `env:`.
- Public repos: also enable CodeQL default setup (see the add-on's `ADDON.md`).
