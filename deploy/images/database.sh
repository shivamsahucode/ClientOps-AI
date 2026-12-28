#!/bin/sh
set -eu
# Refuse an in-place switch between glibc and musl before the image can chown data.
if [ -s "$PGDATA/PG_VERSION" ] && [ ! -f "$PGDATA/.clientops-alpine-16" ]; then
    echo "Existing PostgreSQL cluster detected. Keep the old image and restore a logical backup into a fresh Alpine volume. See docs/release-readiness.md." >&2
    exit 78
fi
exec /usr/local/bin/docker-entrypoint.sh "$@"
