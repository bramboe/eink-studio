#!/bin/sh
# Start the E-Ink Studio core. Works as an HA app (options from /data/options.json)
# and standalone mode (settings through environment variables).
set -e

# Home Assistant base images start this script under s6-overlay, which keeps the
# container environment (including SUPERVISOR_TOKEN) in /run/s6/container_environment
# instead of passing it on. Load it so the core can detect Supervisor and call HA.
S6_ENV=/run/s6/container_environment
if [ -z "${SUPERVISOR_TOKEN:-}" ] && [ -d "$S6_ENV" ]; then
    for f in "$S6_ENV"/*; do
        [ -f "$f" ] || continue
        name=$(basename "$f")
        case "$name" in
            *[!A-Za-z0-9_]*|[0-9]*) continue ;;
        esac
        export "$name=$(cat "$f")"
    done
fi

cd /opt/eink_studio
exec python3 -m eink_studio --host 0.0.0.0 --port "${EINK_STUDIO_PORT:-8099}" \
    --frame-port "${EINK_STUDIO_FRAME_PORT:-8766}"
