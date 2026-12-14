<img src="app/static/icons/icon.svg" alt="" width="96" height="96">

# Where is My Polestar

An unofficial web app that estimates when your Polestar, shipped from South Korea, arrives at
your dealer in Sweden or Norway, and which ship it is most likely on.

> Unofficial fan project. Not affiliated with or endorsed by Polestar.

## Getting started

Requires Docker with Compose.

```
cp .env.example .env
docker compose up -d --wait
```

This downloads the published image from GitHub Container Registry; nothing is built
locally. Set `APP_VERSION` in `.env` to run a given release (e.g. `0.7.0`); empty means
`latest`. To update: `docker compose pull && docker compose up -d --wait`.

Then open http://localhost:8000. To run it behind nginx and Cloudflare, see
[docs/reverse-proxy.md](docs/reverse-proxy.md).

The app keeps its data (SQLite) in `./data` next to `compose.yaml`. Docker creates the
folder on first start, and the container hands it to its own non-root user.

### Published images

Each release `vX.Y.Z` is published to GitHub Container Registry as
`ghcr.io/tubalainen/whereismypolestar:X.Y.Z` (and `:X.Y`). `:latest` follows `main`. To build from source instead, add `compose.dev.yaml`:
`COMPOSE_FILE=compose.yaml:compose.dev.yaml docker compose up -d --wait --build`.

### Moving data from the old `data` volume

Versions up to v0.6.0 kept the data in a named Docker volume (`<project>_data`). To move
it into `./data`, run this in the folder with `compose.yaml`, with `<project>` set to the
compose project name (`docker volume ls` shows it):

```
docker compose -p <project> down
mkdir -p data
docker run --rm -v <project>_data:/from:ro -v "$PWD/data":/to python:3.14-slim cp -a /from/. /to/
docker compose -p <project> up -d --wait
```

Check that the app shows its data, then remove the old volume with
`docker volume rm <project>_data`.

## Development

See [CLAUDE.md](CLAUDE.md) for the stack, commands and how work is organized.

## License

MIT, see [LICENSE](LICENSE).
