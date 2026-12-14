# Where is My Polestar

An unofficial web app that estimates when a Polestar built in South Korea reaches the
dealer in Sweden or Norway, from the customer's order milestones and the likely car
carrier's live AIS position, plus 5 work days for detailing and pickup scheduling.

## Stack

- Python 3.14 with `uv`. The core is data work (ship matching, routes, ETA and work-day
  math), which Python handles simply.
- FastAPI + Jinja2 templates (+ HTMX for interactive parts): server-rendered pages, no
  separate frontend build.
- SQLite in `./data` on the host (bind mount, see `compose.yaml`) for ship positions and cached data.
- pytest (+ httpx) for tests, ruff for lint and format.
- Docker base image `python:3.14-slim`: official, small, glibc for binary wheels.
  Multi-stage build with `uv`; the runtime image keeps the dev tools so lint and tests run
  inside it.
- Look and feel: minimal, light/dark, thin sans-serif, one muted accent, in the spirit of
  Polestar but with no Polestar logos, fonts, images or trademarks beyond the name in
  plain text. Always show "Unofficial, not affiliated with Polestar".

## Commands

| Purpose | Command |
|---|---|
| Install dependencies | `docker compose build` |
| Run | `docker compose up -d --wait` (http://localhost:8000; on the lab server see `.claude/rules/lab-server.md`) |
| Test | `docker compose run --rm --no-deps app pytest` |
| E2E | `docker compose up -d --wait && docker compose run --rm --no-deps -e BASE_URL=http://app:8000 app pytest tests/e2e -o addopts=""` |
| Lint / format | `docker compose run --rm --no-deps app sh -c "ruff check . && ruff format --check ."` |

`compose.yaml` pulls the published image from ghcr.io. Development, CI and lab-server
branch copies build from source instead: run the commands above with
`COMPOSE_FILE=compose.yaml:compose.dev.yaml` set (CI sets it in `ci.yml`).

Run lint and tests before every push.

Live ship data: the app holds 2 aisstream.io connections and the account allows 3. The
`main` copy on the lab server collects data; start branch test copies with
`AIS_COLLECTOR=off` in front of `docker compose ... up` unless the branch needs live data
(then stop the `main` copy's collector first).

## How we work

- GitHub issues are the backlog. Every change goes through a PR to `main`.
  Rules: `.claude/rules/workflow.md`.
- Tests follow `.claude/rules/testing.md`: the full suite runs on every PR, and every
  fix adds a test that fails before the fix.
- `/backlog` turns an idea into issues. `/task <n>` solves issue #n and opens a PR.
- The user approves, Claude executes: Claude merges only when the user says so in chat.
- After merges, propose a release with /release (patch: fixes and small changes,
  minor: new features, major: breaking changes). The user approves version and notes.
- Plain language works too, in English or Swedish ("work on #12", "skapa issues för det här").

## Add-ons

Optional parts of the kit `tubalainen/claude-baseline`, in use in this project:

- `docker-lab`
- `release`
- `production` (rules: `.claude/rules/ci-cd.md`)

Available: `docker-lab` (Docker + lab server), `release` (versions and `/release`),
`production` (image publishing, security scan, Dependabot), `parallel` (several sessions
in worktrees, `/integrate`). To add one when the user asks ("add the release add-on"):
clone the kit to the scratchpad (`gh repo clone tubalainen/claude-baseline <dir> -- --depth 1`),
follow `addons/<name>/ADDON.md` on a branch, open a PR, and list it above.

## Language

English for code, comments, commits, issues, PRs and docs, unless the user says otherwise.
Reply to the user in the language they write in.
