"""Find computers that share folders, and ask one which folders it shares.

Many of them announce themselves in no way, so every address in the network of Home Assistant is tried for a moment on
the port for shared folders. That happens only when someone opens the form to connect a NAS. No name or password is
tried: the name of a computer is in what it says before anyone signs in.
"""

from __future__ import annotations

import ipaddress
import json
import socket
import struct
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

SMB = 445
_WAIT = 0.7  # seconds for a computer in the same house to answer
_LARGEST_ANSWER = 1024 * 1024


def networks(supervisor_token: str | None) -> list[ipaddress.IPv4Network]:
    """The home networks Home Assistant is in. Of a large one, only the 254 addresses around its own."""
    if supervisor_token:
        request = urllib.request.Request(
            "http://supervisor/network/info", headers={"Authorization": f"Bearer {supervisor_token}"}
        )
        with urllib.request.urlopen(request, timeout=10) as answer:
            interfaces = json.load(answer)["data"]["interfaces"]
        own = [
            address
            for interface in interfaces
            if interface.get("connected", True)
            for address in (interface.get("ipv4") or {}).get("address") or []
        ]
    else:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))  # sends nothing: it only picks the way out
            own = [probe.getsockname()[0] + "/24"]
    found = {}
    for address in own:
        here = ipaddress.IPv4Interface(address)
        if here.ip.is_private and not here.ip.is_loopback and not here.ip.is_link_local:
            size = max(here.network.prefixlen, 24)
            found[ipaddress.IPv4Interface(f"{here.ip}/{size}").network] = None
    return list(found)[:4]


def _answers(address: str) -> bool:
    try:
        with socket.create_connection((address, SMB), timeout=_WAIT):
            return True
    except OSError:
        return False


def find(supervisor_token: str | None) -> list[dict]:
    """Every computer in the home network that shares folders: its address and its name."""
    addresses = [str(host) for network in networks(supervisor_token) for host in network.hosts()]
    if not addresses:
        return []
    with ThreadPoolExecutor(max_workers=64) as pool:
        there = [a for a, answers in zip(addresses, pool.map(_answers, addresses), strict=True) if answers]
        names = list(pool.map(name_of, there))
    found = [{"address": a, "name": name or a} for a, name in zip(there, names, strict=True)]
    return sorted(found, key=lambda nas: nas["name"].casefold())


def name_of(address: str, port: int = SMB) -> str | None:
    """How this computer calls itself. It says so in its first answer to someone who is about to sign in."""
    import spnego
    from smbprotocol.connection import Connection
    from smbprotocol.exceptions import MoreProcessingRequired
    from smbprotocol.session import SMB2SessionSetupRequest

    connection = Connection(uuid.uuid4(), address, port, require_signing=False)
    try:
        connection.connect(timeout=5)
        hello = SMB2SessionSetupRequest()
        hello["security_mode"] = connection.client_security_mode
        # The library wants a name and password before it starts; this first message holds neither.
        hello["buffer"] = spnego.client("-", "-", hostname=address, protocol="ntlm").step()
        try:
            answer = connection.receive(connection.send(hello, credit_request=1), timeout=5)
        except MoreProcessingRequired as more:
            answer = more.header
        return _name_in(answer["data"].get_value())
    except Exception:  # noqa: BLE001 - without a name it is shown by its address
        return None
    finally:
        try:
            connection.disconnect(close=False)
        except Exception:  # noqa: BLE001
            pass


def _name_in(answer: bytes) -> str | None:
    start = answer.find(b"NTLMSSP\0\x02\0\0\0")
    if start < 0:
        return None
    message = answer[start:]
    try:
        length, _, at = struct.unpack_from("<HHI", message, 40)
        facts, at = message[at : at + length], 0
        while at + 4 <= len(facts):
            kind, size = struct.unpack_from("<HH", facts, at)
            if kind == 1:
                name = facts[at + 4 : at + 4 + size].decode("utf-16-le")
                return name[:60] if name.isprintable() and name.strip() else None
            if kind == 0:
                return None
            at += 4 + size
    except (struct.error, UnicodeDecodeError):
        pass
    return None


# ---------- which folders a computer shares ----------
# Asked the way Windows does: a small remote call (NetShareEnum) through the pipe "srvsvc".
_SERVICE = uuid.UUID("4b324fc8-1670-01d3-1278-5a47bf6ee188").bytes_le + struct.pack("<I", 3)
_ENCODING = uuid.UUID("8a885d04-1ceb-11c9-9fe8-08002b104860").bytes_le + struct.pack("<I", 2)
_REQUEST, _RESPONSE, _BIND, _BIND_ACK, _LAST = 0, 2, 11, 12, 2


def _packet(kind: int, body: bytes) -> bytes:
    return struct.pack("<BBBB4sHHI", 5, 0, kind, 3, b"\x10\0\0\0", 16 + len(body), 0, 1) + body


def _receive(pipe, kind: int) -> bytes:
    """The body of an answer, which can come in several packets."""
    whole, buffer = b"", b""

    def fill(size: int) -> None:
        nonlocal buffer
        while len(buffer) < size:
            part = pipe.read(65536)
            if not part:
                raise ValueError("The answer stopped halfway")
            buffer += part

    while True:
        fill(16)
        _, _, got, flags, _, size, _, _ = struct.unpack("<BBBB4sHHI", buffer[:16])
        if got != kind or size < 24:
            raise ValueError("Not the answer to this question")
        fill(size)
        whole, buffer = whole + buffer[24 if kind == _RESPONSE else 16 : size], buffer[size:]
        if len(whole) > _LARGEST_ANSWER:
            raise ValueError("The answer is too long")
        if flags & _LAST:
            return whole


def shares(pipe, host: str) -> list[str]:
    """The folders this computer shares, without printers and hidden ones."""
    context = struct.pack("<HBB", 0, 1, 0) + _SERVICE + _ENCODING
    pipe.write(_packet(_BIND, struct.pack("<HHIB3x", 4280, 4280, 0, 1) + context))
    _receive(pipe, _BIND_ACK)
    server = f"\\\\{host}\0"
    name = struct.pack("<III", len(server), 0, len(server)) + server.encode("utf-16-le")
    name += b"\0" * (-len(name) % 4)
    question = struct.pack("<I", 0x20000) + name
    question += struct.pack("<IIIII", 1, 1, 0x20004, 0, 0) + struct.pack("<III", 0xFFFFFFFF, 0x20008, 0)
    pipe.write(_packet(_REQUEST, struct.pack("<IHH", len(question), 0, 15) + question))
    return _share_names(_receive(pipe, _RESPONSE))


def _share_names(answer: bytes) -> list[str]:
    status = struct.unpack_from("<I", answer, len(answer) - 4)[0]
    if status:
        raise PermissionError(f"NetShareEnum: {status}")
    _, _, there, count, rows = struct.unpack_from("<IIIII", answer, 0)
    if not there or not rows:
        return []
    if count > 10_000:
        raise ValueError("Too many shared folders")
    at, found = 24, []
    kinds = [struct.unpack_from("<III", answer, at + 12 * row) for row in range(count)]
    at += 12 * count
    for has_name, kind, has_remark in kinds:
        texts = []
        for present in (has_name, has_remark):
            if not present:
                texts.append("")
                continue
            length = struct.unpack_from("<III", answer, at)[2]
            texts.append(answer[at + 12 : at + 12 + 2 * length].decode("utf-16-le").rstrip("\0"))
            at += 12 + 2 * length
            at += -at % 4
        # The highest bit marks what the computer shares for itself, such as C$ and IPC$.
        if kind == 0 and texts[0] and not texts[0].endswith("$"):
            found.append(texts[0])
    return sorted(found, key=str.casefold)
