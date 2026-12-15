"""The connection to one Cubase script session (TW-1723, X-01): every call, the operation lock (TW-1703), the
session pinned for an operation (TW-1402), and the steps that put Cubase back afterwards (TW-1704).

:class:`trackwright.core.base.ServiceBase` holds one and passes its calls through, so the tools keep their names.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from loguru import logger

from trackwright.core.locking import OperationLock
from trackwright.errors import StaleSessionError, TrackwrightError
from trackwright.hostport import HostPort
from trackwright.jsontypes import JsonObject
from trackwright.ops import WRITE_OPS

_INACTIVE = object()


class Cleanup:
    """Steps that put Cubase back after an operation (TW-1704, review findings I-04 and I-05).

    Every step runs even when an earlier one fails, and a failing step never hides the error that ended the
    operation: with :func:`restoring`, cleanup failures go into that error's ``details.cleanup_errors``, or
    become ``CLEANUP_FAILED`` when the operation itself succeeded.
    """

    def __init__(self) -> None:
        self._steps: list[tuple[str, Callable[[], object]]] = []
        self.errors: list[str] = []

    def add(self, what: str, step: Callable[[], object]) -> None:
        self._steps.append((what, step))

    def run(self) -> None:
        steps, self._steps = self._steps, []
        for what, step in steps:
            try:
                step()
            except TrackwrightError as exc:
                logger.warning("cleanup step failed ({}): {}", what, exc)
                self.errors.append(f"{what}: {exc.code}: {exc.message}")


@contextmanager
def restoring() -> Iterator[Cleanup]:
    """Run the registered cleanup steps at the end, keeping the operation's own error (TW-1704)."""
    cleanup = Cleanup()
    try:
        yield cleanup
    except TrackwrightError as exc:
        cleanup.run()
        if cleanup.errors:
            exc.details.setdefault("cleanup_errors", []).extend(cleanup.errors)
        raise
    except BaseException:
        cleanup.run()
        raise
    cleanup.run()
    if cleanup.errors:
        raise TrackwrightError(
            "the operation was done, but putting Cubase back failed: check it in Cubase",
            code="CLEANUP_FAILED",
            details={"cleanup_errors": cleanup.errors},
        )


class CubaseSession:
    """Calls to the script, pinned to one session for an operation; writes refused inside a read."""

    def __init__(self, host: HostPort, operations: OperationLock) -> None:
        self.host = host
        self.operations = operations
        self._local = threading.local()

    @contextmanager
    def operating(self, name: str) -> Iterator[None]:
        """A tool that may write: hold the operation lock and pin the session (see ``operation``)."""
        with self.operations.hold(name), self.pinned():
            yield

    @contextmanager
    def reading(self) -> Iterator[None]:
        """A read-only tool: the session pinned, and any write refused unless an operation is running."""
        outer = getattr(self._local, "reading", False)
        self._local.reading = not self.operations.held
        try:
            with self.pinned():
                yield
        finally:
            self._local.reading = outer

    @contextmanager
    def pinned(self) -> Iterator[None]:
        """Pin the session for the current thread (nested uses keep the outer pin)."""
        if getattr(self._local, "session", _INACTIVE) is not _INACTIVE:
            yield
            return
        self._local.session = None
        try:
            yield
        finally:
            self._local.session = _INACTIVE

    @contextmanager
    def session_free(self) -> Iterator[None]:
        """Calls that name no object (``transport.stop``) are safe in any session: let a cleanup send them
        even after the script reloaded (TW-1704, I-04)."""
        pinned = getattr(self._local, "session", _INACTIVE)
        self._local.session = _INACTIVE
        try:
            yield
        finally:
            self._local.session = pinned

    def call(self, op: str, params: JsonObject | None = None) -> JsonObject:
        if op in WRITE_OPS and getattr(self._local, "reading", False):
            raise TrackwrightError(f"a read-only tool tried to write ({op})", code="INTERNAL_ERROR", details={"op": op})
        pinned = getattr(self._local, "session", _INACTIVE)
        if op in WRITE_OPS and pinned not in (_INACTIVE, None) and self.host.session_id != pinned:
            raise self._session_changed(op)
        if op in WRITE_OPS and isinstance(pinned, str):
            result = self.host.call(op, params, session=pinned)  # the script refuses it if it reloaded
        else:
            result = self.host.call(op, params)
        if pinned is not _INACTIVE:
            current = self.host.session_id
            if pinned is None:
                self._local.session = current
            elif current != pinned:
                raise self._session_changed(op)
        return result

    @staticmethod
    def _session_changed(op: str) -> StaleSessionError:
        return StaleSessionError(
            "Cubase reloaded the script during this operation; it was stopped before any further write. "
            "Run the tool again.",
            details={"op": op},
        )

    def session(self) -> str:
        if self.host.session_id is None:
            self.call("hello")
        session = self.host.session_id
        if session is None:
            raise TrackwrightError("the Cubase script did not report a session", code="NO_SESSION")
        return session
