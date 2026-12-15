"""One Cubase operation at a time (TW-1703, review finding I-03).

A tool drives Cubase's interface state in several steps (select a track, move the cursor, set the
locators, run a command). MCP clients call tools in parallel, and the server runs each in a worker
thread; without a lock, two tools interleave their steps and a delete can land on the track another tool
just selected (reproduced in the simulator). Several MCP servers can also share one bridge.

:class:`OperationLock` serialises operations within the process (re-entrant per thread, so nested
operations do not deadlock) and, given a path, across processes with ``flock``. An operation that cannot
take it in time fails with ``BUSY`` before sending anything to Cubase.
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import threading
import time
from collections.abc import Iterator
from pathlib import Path

from trackwright.errors import TrackwrightError

OPERATION_WAIT = 10.0
"""Seconds an operation waits for another to finish before answering ``BUSY``."""
POLL = 0.05


def busy(what: str, reason: str) -> TrackwrightError:
    return TrackwrightError(
        f"{reason}; {what} did not start (nothing was sent to Cubase): try again when it ends",
        code="BUSY",
        details={"op": what, "outcome": "not_executed"},
    )


class OperationLock:
    """Exclusive access to Cubase for one operation; nested ``hold`` calls in the same thread pass through."""

    def __init__(self, path: Path | None = None, *, wait: float = OPERATION_WAIT) -> None:
        self.path = path
        self.wait = wait
        self._lock = threading.RLock()
        self._local = threading.local()

    @property
    def held(self) -> bool:
        """Whether the current thread holds the lock."""
        return int(getattr(self._local, "depth", 0)) > 0

    @contextlib.contextmanager
    def hold(self, what: str) -> Iterator[None]:
        if self.held:
            self._local.depth += 1
            try:
                yield
            finally:
                self._local.depth -= 1
            return
        deadline = time.monotonic() + self.wait
        if not self._lock.acquire(timeout=self.wait):
            raise busy(what, "another Trackwright operation is still running")
        try:
            fd = self._lock_file(what, deadline)
            self._local.depth = 1
            try:
                yield
            finally:
                self._local.depth = 0
                if fd is not None:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                    os.close(fd)
        finally:
            self._lock.release()

    def _lock_file(self, what: str, deadline: float) -> int | None:
        if self.path is None:
            return None
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    os.close(fd)
                    raise busy(what, "another Trackwright server is running an operation on Cubase") from None
                time.sleep(POLL)
            else:
                return fd
