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

Then open http://localhost:8000. To run it behind nginx and Cloudflare, see
[docs/reverse-proxy.md](docs/reverse-proxy.md).

## Development

See [CLAUDE.md](CLAUDE.md) for the stack, commands and how work is organized.

## License

MIT, see [LICENSE](LICENSE).
