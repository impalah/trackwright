"""Writing files safely: whole or not at all, one writer at a time (TW-1723: moved out of ``workspace`` so the
analysis cache does not depend on the project workspace)."""

from __future__ import annotations

import fcntl
import os
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

__all__ = ["atomic_write", "file_lock"]


def atomic_write(path: Path, data: bytes) -> None:
    """Write through a temporary file in the same folder and rename it, so a reader never sees half a file."""
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        Path(tmp).replace(path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


_THREAD_LOCKS: dict[str, threading.RLock] = {}
_THREAD_LOCKS_GUARD = threading.Lock()


@contextmanager
def file_lock(path: Path) -> Iterator[None]:
    """Exclusive between threads and processes (TW-1709, D-07): a thread lock per file, then ``flock`` on it.

    Every read-modify-write of a workspace JSON file runs inside one, so two tools (or two servers) updating it at
    once both keep their change. The lock file is never followed through a symbolic link."""
    with _THREAD_LOCKS_GUARD:
        thread_lock = _THREAD_LOCKS.setdefault(str(path), threading.RLock())
    with thread_lock:
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)  # closing releases the flock
