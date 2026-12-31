"""The only part of E-Ink Studio that frames on Wi-Fi can reach, in a process with no rights of its own.

It reads a request, refuses everything a frame never asks, and hands the rest to the app over a socket that was
open before it started. The app checks it again (gate.py). Someone who breaks in here finds no files, no Home
Assistant token and no way to open a connection to anything else, so not to the rest of the network either.

Standard library only, and it imports nothing after lock_down(): there are no files left to import from.
"""

import argparse
import asyncio
import base64
import ctypes
import json
import os
import platform
import re
import resource
import socket
import struct
import sys

MAX_HEAD, MAX_BODY, MAX_ANSWER = 4096, 4096, 128 * 1024
MAX_CALLERS, MAX_PER_CALLER = 32, 6
READ_WITHIN, ANSWER_WITHIN = 10, 30
NOBODY = 65534

ROUTES = [
    ("GET", re.compile(r"/")),
    ("POST", re.compile(r"/api/v1/device/(discover|register)")),
    ("GET", re.compile(r"/api/v1/device/[a-z0-9_-]{1,64}/frame")),
    ("POST", re.compile(r"/api/v1/device/[a-z0-9_-]{1,64}/status")),
    ("GET", re.compile(r"/api/v1/device/[a-z0-9_-]{1,64}/firmware")),
    ("GET", re.compile(r"/api/v1/device/[a-z0-9_-]{1,64}/ahead(/[0-9a-f]{32})?")),
    ("GET", re.compile(r"/api/v1/image/[A-Za-z0-9_-]{1,64}")),
]
QUERY = re.compile(r"[A-Za-z0-9_=&-]{0,120}")
HEADERS = {
    "authorization": re.compile(r"[Bb]earer [A-Za-z0-9_-]{1,100}"),
    "if-none-match": re.compile(r'"[0-9a-f]{1,64}"'),
}
SENT_BACK = ("content-type", "etag", "x-ahead")
REASONS = {200: "OK", 204: "No Content", 304: "Not Modified", 400: "Bad Request", 401: "Unauthorized"}


class Refused(Exception):
    """Not something a frame asks. Carries the HTTP status."""


def check(method, path, query, headers, body) -> None:
    """Used on both sides: here, and again in the app, which does not trust this process."""
    texts = [method, path, query, *headers, *headers.values()]
    if not all(isinstance(t, str) for t in texts) or not isinstance(body, bytes) or len(body) > MAX_BODY:
        raise Refused(400)
    if not any(method == m and route.fullmatch(path) for m, route in ROUTES):
        raise Refused(404)
    if not QUERY.fullmatch(query) or (method == "GET" and body):
        raise Refused(400)
    if not all(name in HEADERS and HEADERS[name].fullmatch(value) for name, value in headers.items()):
        raise Refused(400)


def parse_head(head: bytes) -> tuple[str, str, str, dict, int]:
    lines = head.decode("latin-1").split("\r\n")
    first = re.fullmatch(r"([A-Z]{3,7}) (/[!-~]{0,400}) HTTP/1\.[01]", lines[0])
    if not first:
        raise Refused(400)
    path, _, query = first[2].partition("?")
    headers, seen = {}, {}
    for line in lines[1:]:
        if not line:
            continue
        name, colon, value = line.partition(":")
        name = name.lower()
        if not colon or not re.fullmatch(r"[a-z0-9-]{1,40}", name) or name in seen:
            raise Refused(400)
        seen[name] = value.strip(" \t")
    if "transfer-encoding" in seen:
        raise Refused(400)
    length = seen.get("content-length", "0")
    if not re.fullmatch(r"[0-9]{1,6}", length):
        raise Refused(400)
    if int(length) > MAX_BODY:
        raise Refused(413)
    headers = {name: seen[name] for name in HEADERS if name in seen}
    return first[1], path, query, headers, int(length)


class Link:
    """Questions to the app and its answers, one JSON object per line."""

    def __init__(self, reader, writer) -> None:
        self._reader, self._writer = reader, writer
        self._waiting: dict[int, asyncio.Future] = {}
        self._last = 0

    async def ask(self, method, path, query, headers, body) -> tuple[int, dict, bytes]:
        self._last += 1
        number = self._last
        self._waiting[number] = asyncio.get_running_loop().create_future()
        question = {"id": number, "method": method, "path": path, "query": query, "headers": headers}
        question["body"] = base64.b64encode(body).decode()
        try:
            self._writer.write(json.dumps(question).encode() + b"\n")
            await self._writer.drain()
            answer = await asyncio.wait_for(self._waiting[number], ANSWER_WITHIN)
        finally:
            del self._waiting[number]
        return answer["status"], answer["headers"], base64.b64decode(answer["body"])

    async def listen(self) -> None:
        """Until the app closes its side."""
        while line := await self._reader.readline():
            answer = json.loads(line)
            waiting = self._waiting.get(answer["id"])
            if waiting and not waiting.done():
                waiting.set_result(answer)


class Gate:
    def __init__(self, link: Link) -> None:
        self._link = link
        self._callers: dict[str, int] = {}

    async def __call__(self, reader, writer) -> None:
        caller = (writer.get_extra_info("peername") or ("?",))[0]
        if sum(self._callers.values()) >= MAX_CALLERS or self._callers.get(caller, 0) >= MAX_PER_CALLER:
            writer.close()
            return
        self._callers[caller] = self._callers.get(caller, 0) + 1
        try:
            await self._serve(caller, reader, writer)
        except (OSError, asyncio.IncompleteReadError, TimeoutError):
            pass  # gone, or too slow
        finally:
            self._callers[caller] -= 1
            if not self._callers[caller]:
                del self._callers[caller]
            writer.close()

    async def _serve(self, caller, reader, writer) -> None:
        method = path = "?"
        try:
            async with asyncio.timeout(READ_WITHIN):
                method, path, query, headers, length = parse_head(await reader.readuntil(b"\r\n\r\n"))
                check(method, path, query, headers, b"")
                body = await reader.readexactly(length)
            check(method, path, query, headers, body)
            status, back, data = await self._link.ask(method, path, query, headers, body)
        except (Refused, asyncio.LimitOverrunError) as err:
            status = err.args[0] if isinstance(err, Refused) else 431
            back, data = {}, b""
            path = "(refused)"
        if path.startswith("/api/v1/image/"):
            path = "/api/v1/image/…"  # the address is the key to the image
        print(f"{caller} {method} {path} {status}", flush=True)
        lines = [f"HTTP/1.1 {status} {REASONS.get(status, 'Answer')}", "Connection: close"]
        lines += [f"{name}: {back[name]}" for name in SENT_BACK if name in back]
        if status not in (204, 304):
            lines.append(f"Content-Length: {len(data)}")
        writer.write("\r\n".join([*lines, "", ""]).encode("latin-1") + data)
        async with asyncio.timeout(ANSWER_WITHIN):
            await writer.drain()


# --- Giving everything up. Kernel numbers: (x86_64, aarch64).
_ARCH = {"x86_64": (0, 0xC000003E), "aarch64": (1, 0xC00000B7)}
_FORBIDDEN = {
    "socket": (41, 198),
    "connect": (42, 203),
    "bind": (49, 200),
    "execve": (59, 221),
    "execveat": (322, 281),
    "kill": (62, 129),
    "ptrace": (101, 117),
    "process_vm_readv": (310, 270),
    "process_vm_writev": (311, 271),
    "io_uring_setup": (425, 425),
    "pidfd_getfd": (438, 438),
}


def _no_more_connections() -> None:
    """A kernel filter (seccomp) that refuses these calls for the rest of this process's life."""
    column, arch = _ARCH[platform.machine()]
    allow, refuse, kill = 0x7FFF0000, 0x00050000 | 1, 0x80000000
    numbers = [row[column] for row in _FORBIDDEN.values()]

    def step(code, value, yes=0, no=0):
        return struct.pack("=HBBI", code, yes, no, value)

    load, equal, at_least, answer = 0x20, 0x15, 0x35, 0x06
    code = [step(load, 4), step(equal, arch, 1, 0), step(answer, kill), step(load, 0)]
    code.append(step(at_least, 0x40000000, len(numbers) + 1, 0))  # the x32 names for the same calls
    code += [step(equal, n, len(numbers) - i, 0) for i, n in enumerate(numbers)]
    code += [step(answer, allow), step(answer, refuse)]
    program = ctypes.create_string_buffer(b"".join(code))
    header = ctypes.create_string_buffer(struct.pack("@HP", len(code), ctypes.addressof(program)))
    libc = ctypes.CDLL(None, use_errno=True)
    libc.prctl.argtypes = [ctypes.c_int] + [ctypes.c_ulong] * 4
    if libc.prctl(38, 1, 0, 0, 0) or libc.prctl(22, 2, ctypes.addressof(header), 0, 0):
        raise OSError(ctypes.get_errno(), "seccomp")


def lock_down(empty_dir: str) -> None:
    """Leave the file system, stop being root, and lose the right to connect. Raises if any of it fails."""
    platform.machine()  # remembers its answer; it needs files
    os.chroot(empty_dir)
    os.chdir("/")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NOFILE, (128, 128))
    os.setgroups([])
    os.setgid(NOBODY)
    os.setuid(NOBODY)
    resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))
    _no_more_connections()
    # Do not take the kernel's word for it.
    if os.getuid() != NOBODY or os.geteuid() != NOBODY or os.listdir("/"):
        raise PermissionError("still has rights")
    try:
        socket.socket().close()
    except PermissionError:
        return
    raise PermissionError("can still connect")


async def serve(door: socket.socket, link: socket.socket) -> None:
    link_reader, link_writer = await asyncio.open_connection(sock=link, limit=2 * MAX_ANSWER)
    questions = Link(link_reader, link_writer)
    server = await asyncio.start_server(Gate(questions), sock=door, limit=MAX_HEAD, backlog=32)
    try:
        await questions.listen()
    finally:
        server.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("door", type=int)
    parser.add_argument("link", type=int)
    parser.add_argument("--empty-dir", help="give up all rights, with this as the only folder left")
    args = parser.parse_args()
    door, link = socket.socket(fileno=args.door), socket.socket(fileno=args.link)
    # The loop needs a socket pair of its own, so it comes before lock_down().
    with asyncio.Runner() as runner:
        runner.get_loop()
        if args.empty_dir:
            try:
                lock_down(args.empty_dir)
            except Exception as err:
                print(f"Could not give up rights: {err!r}", file=sys.stderr, flush=True)
                os._exit(78)
        runner.run(serve(door, link))


if __name__ == "__main__":
    main()
