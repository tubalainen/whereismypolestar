# syntax=docker/dockerfile:1
FROM python:3.15-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
# Dev tools (pytest, ruff) are kept so lint and tests run inside the same image.
RUN uv sync --locked --no-install-project
COPY app ./app
COPY tests ./tests
RUN mkdir data

FROM python:3.15-slim
# Install Debian security fixes released after the base image was built, so the image
# does not wait for upstream to rebuild python:3.15-slim (the daily scan fails on them).
RUN apt-get update \
  && apt-get upgrade -y --no-install-recommends \
  && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 appuser && mkdir /app && chown appuser /app
WORKDIR /app
COPY --from=build --chown=appuser /app /app
COPY --chmod=755 docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 FORWARDED_ALLOW_IPS="*"
# The container starts as root only so the entrypoint can give appuser the bind-mounted
# data folder; it then drops to appuser before the app (or any command) runs.
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
