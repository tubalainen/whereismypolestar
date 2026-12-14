# Lab server

Web apps and API services are developed and tested on the lab server, not on the
Windows machine.

| | |
|---|---|
| Host | `totoro`, `192.168.21.7` (Debian, local network). The IP may change: keep it only here and in the SSH config. |
| SSH | `ssh lab` — an alias in `~/.ssh/config` on the Windows machine (see `ADDON.md` of the `docker-lab` add-on). Logs in as `root` with a key. |
| Project folder | `~/projects/<repo>/` |
| Secrets | `~/projects/<repo>/.env` on the server. Never copied to the Windows machine or GitHub. |

## Other containers are off limits

The server runs containers that do not belong to this project. **Never touch them.**
You are logged in as `root`, so nothing on the server stops a mistake: these rules are
the only protection. When in doubt, ask before running a command there.

- Only write inside `~/projects/<repo>/`. Never `rm -rf` anything outside it.

- Only manage this project's stacks, always with an explicit project name:
  `docker compose -p <repo>-<branch> ...`. Never run compose without `-p`.
- Never run `docker system prune`, `docker volume prune`, `docker network prune`,
  `docker image prune`, `docker container prune`, or `docker rm`/`stop`/`kill`/`rmi`
  on anything you did not start for this project.
- Before choosing host ports, check what is in use:
  `ssh lab "docker ps --format '{{.Names}} {{.Ports}}'; ss -ltn"`.
  Pick free ports and pass them as variables (`APP_PORT=...`), never change other stacks.
- Do not change system config on the server (packages, Docker daemon, firewall, users)
  without asking the user first.

## Secrets

- Never print, `cat`, copy or download `.env` from the server. To check that a variable is
  set, check the name only: `ssh lab "grep -c '^DB_PASSWORD=' ~/projects/<repo>/.env"`.
- If a new secret is needed, add the name to `.env.example` and ask the user to add the
  value on the server.

## Deploying a branch for testing

Each branch gets its own folder and compose project, so parallel worktrees never collide:

```
git archive --format=tar HEAD | ssh lab "mkdir -p ~/projects/<repo>/<branch> && tar -xm -C ~/projects/<repo>/<branch>"
ssh lab "cd ~/projects/<repo>/<branch> && { test -f ../.env || cp .env.example ../.env; } && APP_PORT=<free port> ENV_FILE=../.env COMPOSE_FILE=compose.yaml:compose.dev.yaml docker compose -p <repo>-<branch> --env-file ../.env up -d --build"
```

- `git archive` sends only committed files, so commit first. No GitHub credentials are needed
  on the server, and the server's `.env` is never overwritten.
- `tar -m` ignores file times from the Windows machine (the clocks differ slightly).
- If `~/projects/<repo>/.env` is missing it is created from `.env.example` (which holds no
  secrets). If the app needs real secrets, ask the user to add them there.
- Two different things read `.env`: `--env-file` feeds variables used *in* `compose.yaml`
  (ports, image tags), and `env_file:` in `compose.yaml` passes variables *into* the
  container. `ENV_FILE` tells `compose.yaml` where the file is (see `docker.md`).
- `<repo>` and `<branch>` here are lowercased, with every character other than `a-z`,
  `0-9`, `-` and `_` replaced by `-`. Compose rejects other project names ("invalid
  project name"). Examples: `feat/Login` → `feat-login`, `release-v0.1.0` → `release-v0-1-0`.
- Check it: `ssh lab "docker compose -p <repo>-<branch> ps"` and the logs
  (`... logs --tail 100`). Report the URL: `http://192.168.21.7:<port>`.
- Clean up when the PR is merged or closed:
  `ssh lab "cd ~/projects/<repo>/<branch> && docker compose -p <repo>-<branch> down && cd .. && rm -rf <branch>"`.
  Add `-v` to `down` only for throwaway data.
