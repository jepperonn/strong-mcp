#!/bin/sh
# The volume is mounted as root; fix ownership, then drop privileges for the server.
set -e
mkdir -p "$DATA_DIR"
chown -R strong:strong "$DATA_DIR"
exec setpriv --reuid=strong --regid=strong --init-groups "$@"
