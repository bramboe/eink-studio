#!/bin/sh
# Start the PicPak Builder core. Works as an HA app (options from /data/options.json)
# and standalone mode (settings through environment variables).
set -e
cd /opt/picpak
exec python3 -m picpak --host 0.0.0.0 --port "${PICPAK_PORT:-8099}"
