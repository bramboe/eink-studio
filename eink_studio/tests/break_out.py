"""Pretend the process behind the frame port was taken over, and try to get somewhere. Linux, as root.

Run by try_frame_port.sh inside the app's own container, next to the running app.
"""

import ctypes
import encodings.idna  # noqa: F401 - used by connect(), and there are no files to load it from later
import os
import socket
import subprocess
import sys
import tempfile

sys.path.insert(0, "/opt/eink_studio/eink_studio")
import frame_gate  # noqa: E402

libc = ctypes.CDLL(None, use_errno=True)


def raw(number, *args):
    """The kernel call itself, past anything Python does."""
    result = libc.syscall(ctypes.c_long(number), *(ctypes.c_long(a) for a in args))
    if result < 0:
        raise OSError(ctypes.get_errno(), "refused")


def become_root():
    os.setuid(0)


def main():
    app = int(sys.argv[1])
    inherited, _other = socket.socket(), None  # as if a connection was left over
    column = 0 if os.uname().machine == "x86_64" else 1
    calls = {name: numbers[column] for name, numbers in frame_gate._FORBIDDEN.items()}
    empty = tempfile.mkdtemp()
    os.chmod(empty, 0o555)  # as gate.py does
    frame_gate.lock_down(empty)
    tries = {
        "read the data": lambda: open("/data/devices.json"),
        "read Home Assistant's settings": lambda: os.listdir("/homeassistant"),
        "read the app's token": lambda: open(f"/proc/{app}/environ"),
        "write a file": lambda: open("/here", "w"),
        "climb out of the folder": lambda: open("../../../../etc/passwd"),
        "mount or chroot again": lambda: os.chroot("/"),
        "become root": become_root,
        "start a program": lambda: subprocess.run(["/bin/sh", "-c", "true"], check=True),
        "make another process": os.fork,
        "stop the app": lambda: os.kill(app, 9),
        "connect to the app": lambda: socket.create_connection(("127.0.0.1", 8099), 2),
        "connect to Home Assistant": lambda: socket.create_connection(("172.30.32.1", 8123), 2),
        "send over UDP": lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM),
        "reuse an open socket": lambda: inherited.connect(("127.0.0.1", 8099)),
        **{f"kernel call {name}": lambda n=n: raw(n, 1, 1, 0, 0, 0, 0) for name, n in calls.items()},
    }
    failed = False
    for name, attempt in tries.items():
        try:
            attempt()
        except (OSError, ImportError) as err:
            print(f"  refused: {name} ({type(err).__name__})")
        else:
            failed = True
            print(f"  POSSIBLE: {name}")
    sys.stdout.flush()
    os._exit(failed)


main()
