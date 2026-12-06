#!/bin/sh
# The API brings the database up to date before it starts; the worker just starts.
set -e
if [ "$(id -u)" = "0" ]; then
  # Started as root: files uploaded before the API ran as its own user belong to root, so
  # hand them over (only those, so it is quick), then carry on as that user.
  files="${FILES_DIR:-var/files}"
  mkdir -p "$files"
  find "$files" ! -user app -exec chown app:app {} +
  # HOME too: libraries look there (asyncpg checks ~/.postgresql), and /root is closed.
  HOME=/app exec setpriv --reuid=app --regid=app --init-groups "$0" "$@"
fi
if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
  alembic upgrade head
fi
exec "$@"
