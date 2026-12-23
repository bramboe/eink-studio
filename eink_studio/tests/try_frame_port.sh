#!/bin/bash
# Start the app as Home Assistant does and check that the frame port is shielded: try_frame_port.sh IMAGE
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
# Started without the init system of the Home Assistant image, which is not what is tested here.
box=$(docker run -d --entrypoint /run.sh -e SUPERVISOR_TOKEN=not-a-real-token -e EINK_STUDIO_INSTALL_INTEGRATION=0 \
    -v "$here:/tests:ro" -p 127.0.0.1:8766:8766 "$1")
trap 'docker logs "$box" 2>&1 | tail -40; docker rm -f "$box" >/dev/null' EXIT
for _ in $(seq 60); do curl -fsS -m 2 http://127.0.0.1:8766/ 2>/dev/null && break; sleep 1; done
echo
curl -fsS -m 5 http://127.0.0.1:8766/ | grep -q "E-Ink Studio frames"
curl -fsS -m 5 -d '{"mac":"02:00:00:00:33:9E","kind":"picpak_studio"}' http://127.0.0.1:8766/api/v1/device/discover | grep -q registered
test "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8766/api/devices)" = 404

# With more rights than anything in the app has: otherwise the gate cannot even be looked into.
docker exec --privileged -i "$box" python3 - <<'PY'
import os, urllib.error, urllib.request
# The running process itself: no rights, no token, no files, a kernel filter.
found = {}
for pid in filter(str.isdigit, os.listdir("/proc")):
    try:
        line = open(f"/proc/{pid}/cmdline").read()
        found[pid] = line
    except OSError:
        pass
gate = next(p for p, line in found.items() if "frame_gate.py" in line)
status = dict(row.split(":\t", 1) for row in open(f"/proc/{gate}/status").read().splitlines() if ":\t" in row)
assert status["Uid"].split() == ["65534"] * 4, status["Uid"]
assert status["Groups"].strip() == "", status["Groups"]
assert int(status["CapEff"], 16) == int(status["CapPrm"], 16) == 0
assert status["Seccomp"].strip() == "2" and status["NoNewPrivs"].strip() == "1"
assert "TOKEN" not in open(f"/proc/{gate}/environ").read()
assert os.listdir(f"/proc/{gate}/root/") == []
print("the running gate has no rights, no token and no files")
# The app refuses callers that are not Home Assistant, also when they claim to be.
for headers in ({}, {"X-Forwarded-For": "172.30.32.2"}):
    try:
        urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8099/api/devices", headers=headers))
        raise SystemExit("the app answered a stranger")
    except urllib.error.HTTPError as err:
        assert err.code == 403, err.code
print("the app answers only Home Assistant")
PY
app=$(docker exec "$box" sh -c 'for p in /proc/[0-9]*; do tr "\0" " " < $p/cmdline 2>/dev/null | grep -q "m eink_studio" && basename $p && break; done')
docker exec "$box" python3 /tests/break_out.py "$app"
