#!/bin/sh
#
# Entrypoint for the TikTok Recorder management container.
#
#   1. creates the runtime data directories inside the mounted volumes;
#   2. optionally realigns the unprivileged "app" user with PUID/PGID so files
#      written through bind mounts are owned by the expected host user;
#   3. drops root privileges and execs the container command.
#
# Set PUID/PGID to match your host user (id -u / id -g) when using bind mounts.
set -eu

DATA_DIR="${TR_DATA_DIR:-/data}"
RECORDINGS_DIR="${TR_RECORDINGS_DIR:-/recordings}"
LOGS_DIR="${TR_LOGS_DIR:-/logs}"

create_dirs() {
    mkdir -p \
        "$DATA_DIR" \
        "$RECORDINGS_DIR/staging" \
        "$RECORDINGS_DIR/completed" \
        "$RECORDINGS_DIR/failed" \
        "$LOGS_DIR"
}

# Already unprivileged (for example `docker run --user 1000:1000`): nothing to
# fix up, just make sure the mount points exist and start the command.
if [ "$(id -u)" != "0" ]; then
    create_dirs 2>/dev/null || true
    exec "$@"
fi

create_dirs

PUID="${PUID:-1000}"
PGID="${PGID:-1000}"
if [ "$PUID" != "1000" ] || [ "$PGID" != "1000" ]; then
    groupmod -o -g "$PGID" app >/dev/null 2>&1 || true
    usermod -o -u "$PUID" -g "$PGID" app >/dev/null 2>&1 || true
fi

# Bind mounts keep the host's ownership; make the volume roots writable by the
# unprivileged user that is about to run the backend.
chown -R app:app "$DATA_DIR" "$RECORDINGS_DIR" "$LOGS_DIR" 2>/dev/null || true

exec gosu app "$@"
