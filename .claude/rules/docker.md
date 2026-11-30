# Docker rules (web apps and APIs)

A **web app** is anything served over HTTP: a frontend, an API, or both. It runs in
Docker + Docker Compose, locally and in CI. `docker compose up` must be enough to start
the whole app (app + database + other services). The base image and the reason for it
are recorded in CLAUDE.md under "Stack"; changing it later is its own issue.

## Images and files

- **You choose the base image** from what is being built. Prefer official images
  (`node`, `python`, `mcr.microsoft.com/dotnet/aspnet`, `golang`, `nginx`, ...) with a
  pinned tag (`node:22-alpine`, never `latest`), slim/alpine unless the stack needs
  glibc or native build tools, and multi-stage builds (SDK stage, small runtime stage).
- Required files: `Dockerfile`, `compose.yaml`, `.dockerignore`, `.env.example`.
  - `.dockerignore` excludes at least `.git`, `.env*` (except `.env.example`),
    `.claude/`, `node_modules/` and build output.
  - Secrets come from `.env` (gitignored), never from the image or `compose.yaml`.
    Pass them to the app with a path the lab-server deploy can override:

    ```yaml
    env_file:
      - path: ${ENV_FILE:-.env}
        required: false
    ```
  - Run the app as a non-root user in the runtime image.
  - Add a `healthcheck` for each service; use `depends_on: condition: service_healthy`.
- The commands in CLAUDE.md (install, test, lint, run) go through compose, e.g.
  `docker compose run --rm app <test command>`. CI builds the image and runs the tests
  inside it.
- Development and testing run on the lab server (see `lab-server.md`), not in Docker on
  the Windows machine.

## Several stacks side by side

Each branch gets its own compose project on the lab server, so:

- Never set `container_name:` in `compose.yaml`.
- Host ports come from variables with defaults, e.g. `"${APP_PORT:-3000}:3000"`.
- Stop what you started (`docker compose -p <project> down`); add `-v` only for
  throwaway data.
