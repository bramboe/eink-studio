"""The app's side of the frame port: start frame_gate.py with nothing to steal, and answer what it passes on."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import socket
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

from .frame_gate import MAX_ANSWER, SENT_BACK, Refused, check

_LOGGER = logging.getLogger(__name__)
_LINE = 32 * 1024
_AT_ONCE = 8


async def ask_app(app, method: str, path: str, query: str, headers: dict, body: bytes) -> tuple:
    """One request to an ASGI app, without a network in between."""
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": quote(path).encode(),
        "root_path": "",
        "query_string": query.encode(),
        "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
        "client": None,
        "server": ("frames", 0),
    }
    status, back, data, sent = 500, {}, b"", False

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        nonlocal status, back, data
        if message["type"] == "http.response.start":
            status = message["status"]
            back = {k.decode().lower(): v.decode() for k, v in message["headers"]}
        elif message["type"] == "http.response.body":
            data += message.get("body", b"")

    await app(scope, receive, send)
    return status, back, data


async def answer(app, line: bytes) -> bytes | None:
    """One line from the gate. It may have been taken over, so nothing in it is taken for granted."""
    try:
        asked = json.loads(line)
        number = asked["id"]
        request = [asked["method"], asked["path"], asked["query"], asked["headers"]]
        request.append(base64.b64decode(asked["body"], validate=True))
        if type(number) is not int or not isinstance(asked["headers"], dict):
            raise Refused(400)
        check(*request)
    except (ValueError, KeyError, TypeError, RecursionError, Refused):
        _LOGGER.warning("Refused a request from the frame port")
        return None
    try:
        status, headers, data = await ask_app(app, *request)
    except Exception:
        _LOGGER.exception("A request from a frame failed")
        status, headers, data = 500, {}, b""
    if len(data) > MAX_ANSWER // 2:
        status, headers, data = 500, {}, b""
    kept = {k: v for k, v in headers.items() if k in SENT_BACK}
    reply = {"id": number, "status": status, "headers": kept, "body": base64.b64encode(data).decode()}
    return json.dumps(reply).encode() + b"\n"


async def _converse(app, link: socket.socket) -> None:
    reader, writer = await asyncio.open_connection(sock=link, limit=_LINE)
    room, busy = asyncio.Semaphore(_AT_ONCE), set()

    async def one(line):
        try:
            reply = await answer(app, line)
            if reply:
                writer.write(reply)
                await writer.drain()
        except OSError:
            pass  # the gate stopped
        finally:
            room.release()

    try:
        while line := await reader.readline():
            await room.acquire()
            task = asyncio.create_task(one(line))
            busy.add(task)
            task.add_done_callback(busy.discard)
    except (ValueError, OSError):
        pass  # an endless line, or it stopped
    finally:
        for task in busy:
            task.cancel()
        writer.close()


async def _run_once(app, door: socket.socket) -> int:
    ours, theirs = socket.socketpair()
    with tempfile.TemporaryDirectory(prefix="frame-gate-") as empty, theirs:
        os.chmod(empty, 0o555)
        command = [sys.executable, "-I", "-S", str(Path(__file__).with_name("frame_gate.py"))]
        command += [str(door.fileno()), str(theirs.fileno())]
        if os.geteuid() == 0:  # always so in Home Assistant
            command += ["--empty-dir", empty]
        # An empty environment: the token of Home Assistant is in ours.
        process = await asyncio.create_subprocess_exec(
            *command,
            env={"PYTHONUTF8": "1"},
            stdin=asyncio.subprocess.DEVNULL,
            pass_fds=(door.fileno(), theirs.fileno()),
        )
        theirs.close()
        try:
            await _converse(app, ours)
        finally:
            if process.returncode is None:
                try:
                    process.terminate()
                except ProcessLookupError:
                    pass
            code = await process.wait()
        return code


async def serve_frames(app, host: str, port: int) -> None:
    """Keep the frame port open. If the gate cannot give up its rights, the port stays closed."""
    try:
        door = socket.create_server((host, port), backlog=32)
    except OSError as err:
        _LOGGER.error("Frames on Wi-Fi cannot call in: port %s is not available (%s)", port, err)
        return
    with door:
        door.setblocking(False)
        _LOGGER.info("Frames on Wi-Fi can call in on port %s", door.getsockname()[1])
        while True:
            code = await _run_once(app, door)
            if code == 78:
                _LOGGER.error(
                    "The frame port stays closed: it could not be shielded from the rest of the app"
                )
                return
            _LOGGER.warning("The frame port stopped (%s); starting it again", code)
            await asyncio.sleep(2)
