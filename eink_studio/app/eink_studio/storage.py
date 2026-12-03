"""Atomic file replacement and per-file transactions for the single app process."""

import json
from functools import wraps
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock

_locks = {}
_guard = RLock()


def file_lock(path: Path):
    with _guard:
        return _locks.setdefault(path.resolve(), RLock())


def transaction(filename):
    """Hold the file lock over a synchronous read-modify-write operation."""

    def decorate(function):
        @wraps(function)
        def run(settings, *args, **kwargs):
            with file_lock(settings.data_dir / filename):
                return function(settings, *args, **kwargs)

        return run

    return decorate


def _atomic_bytes(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(path):
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            tmp = Path(stream.name)
        try:
            tmp.write_bytes(data)
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def write_json(path, value):
    _atomic_bytes(path, json.dumps(value, ensure_ascii=False, indent=2).encode())


def _read_json(path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback
