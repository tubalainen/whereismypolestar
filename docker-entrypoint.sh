#!/bin/sh
# Starts the app as the non-root user "appuser".
#
# /app/data is a folder on the host (compose.yaml: ./data:/app/data). Docker creates it
# as root when it does not exist, and data copied from an old volume may be owned by
# root too. So when the container starts as root, hand the folder to appuser first,
# then drop root for good. Started as another user (docker run --user ...), it just runs.
set -e

if [ "$(id -u)" = "0" ]; then
    mkdir -p /app/data
    find /app/data \( ! -user appuser -o ! -group appuser \) -exec chown appuser:appuser {} +
    exec setpriv --reuid=appuser --regid=appuser --init-groups --inh-caps=-all -- "$@"
fi

exec "$@"
