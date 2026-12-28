#!/bin/bash
# Read notes from a real Samba server, and run Obsidian's own program: try_vault_sources.sh IMAGE [with-obsidian]
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
net=$(docker network create "vault-$$")
nas=$(docker run -d --network "$net" --network-alias nas alpine:3.22 sh -ec '
    apk add -q --no-cache samba
    adduser -D reader && printf "pw-test\npw-test\n" | smbpasswd -a -s reader
    mkdir -p "/notes/Vault/Food" /notes/Vault/.obsidian /notes/Empty /closed
    echo soup > "/notes/Vault/Food/Soupe épicée.md"; printf -- "---\neink: note\n---\nHi" > /notes/Vault/House.md
    echo x > /notes/Vault/.obsidian/hidden.md; ln -s /etc/passwd /notes/Vault/link.md; chmod 700 /closed
    printf "[global]\nserver min protocol = SMB2_10\nmap to guest = Bad User\n[open]\npath=/notes\nread only=yes\nguest ok=yes\n[notes]\npath=/notes\nread only=yes\n[closed]\npath=/closed\nvalid users=root\n" > /etc/samba/smb.conf
    exec smbd -F --no-process-group --debug-stdout')
trap 'docker logs "$nas" 2>&1 | tail -20; docker rm -f "$nas" >/dev/null; docker network rm "$net" >/dev/null' EXIT
docker run --rm -i --network "$net" --entrypoint python3 -e WITH_OBSIDIAN="${2:-}" "$1" - <<'PY'
import os, subprocess, tempfile, time
from pathlib import Path
import socket
from eink_studio import nas_search, vault
from eink_studio.vault_sources import Account, Nas, NeedsLogin, VaultError

def nas(address, user="reader", password="pw-test"):
    return Nas(address, user, password)

for _ in range(60):
    try:
        with nas("nas/notes") as there:
            shown = there.browse()
        break
    except VaultError as err:
        assert "does not answer" in str(err), err
        time.sleep(1)
assert shown["folders"] == ["//nas/notes/Empty", "//nas/notes/Vault"], shown
with nas("nas") as there:
    assert there.browse()["folders"] == ["//nas/closed", "//nas/notes", "//nas/open"], there.browse()

# Found by itself, with its name, in the network this container is in.
address = socket.gethostbyname("nas")
assert nas_search._answers(address)
name = nas_search.name_of(address)
print("name", name)
assert name and name.isupper()

# Without a password: what is open to everyone, and a question to sign in for the rest.
with nas("nas/open/Vault", "", "") as there:
    assert "House.md" in there.notes()
    assert there.read("House.md").endswith(b"Hi")
with nas("nas", "", "") as there:
    assert "//nas/open" in there.browse()["folders"]
try:
    with nas("nas/notes", "", "") as there:
        raise SystemExit(f"open to everyone: {there.browse()}")
except NeedsLogin:
    pass

wrong = []
for args, message in (
    (("nas/notes", "reader", "wrong"), "does not accept"),
    (("nas/notes", "nobody-here", "pw-test"), "does not accept"),
    (("nas/nothing",), "no shared folder"),
    (("nas/closed",), "may not open"),
    (("nas/notes/Nope",), "not on your NAS"),
    (("nowhere.invalid/notes",), "does not answer"),
):
    try:
        with nas(*args) as there:
            wrong.append((args, "worked", there.browse()))
    except VaultError as err:
        if message not in str(err):
            wrong.append((args, str(err), repr(err.__cause__), hex(getattr(err.__cause__, "ntstatus", 0))))

print("wrong:", *wrong, sep="\n")

data = Path(tempfile.mkdtemp())
login = {"type": "nas", "address": "nas/notes/Vault", "username": "reader", "password": "pw-test"}
vault.connect(data, login)
vault._running.join()
status = vault.status(data)
assert status["error"] is None, status
copied = sorted(str(p.relative_to(data / "obsidian")) for p in (data / "obsidian").rglob("*") if p.is_file())
print("copied", copied)
assert {"Food/Soupe épicée.md", "House.md"} <= set(copied) <= {"Food/Soupe épicée.md", "House.md", "link.md"}
assert not any("root:" in (data / "obsidian" / p).read_text() for p in copied)
assert (data / "obsidian/House.md").read_text().endswith("Hi")

if os.environ["WITH_OBSIDIAN"]:
    account = Account(data)
    assert account.available()
    try:
        account.vaults()
    except VaultError as err:
        assert "Sign in" in str(err), err
    folder = Path(account._program()).parents[2]
    subprocess.run(["node", "-e", "new (require('better-sqlite3'))(':memory:').exec('select 1')"], cwd=folder, check=True)
    print("Obsidian's program runs")
else:
    assert not Account.available()
assert not wrong
print("all good")
PY
