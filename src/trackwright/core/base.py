"""Shared machinery of the Cubase service: session, references, track and target resolution."""

from __future__ import annotations

import functools
import re
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Concatenate, Protocol, TypeVar

from loguru import logger

from trackwright.core.locking import OperationLock
from trackwright.core.models import ParameterInfo, TrackInfo, Value
from trackwright.core.policy import WritePolicy
from trackwright.core.refs import ObjectRef, TrackSelector
from trackwright.core.tags import CHANNEL_TAGS, Channel
from trackwright.core.timing import Timing
from trackwright.errors import (
    NotFoundError,
    PreconditionFailedError,
    RequestTimeoutError,
    StaleSessionError,
    TrackwrightError,
    VerificationFailedError,
)
from trackwright.exports import ExportedFile, ExportInspector
from trackwright.hostport import HostPort
from trackwright.jsontypes import JsonObject
from trackwright.ops import WRITE_OPS
from trackwright.workspace import Workspace

if TYPE_CHECKING:
    from trackwright.analysis.speech import SpeechActivity

T = TypeVar("T")


class ExportFinder(Protocol):
    def find(self, folder: Path, since: float, suffixes: frozenset[str] = ...) -> list[ExportedFile]: ...

    def duration(self, path: Path) -> float | None: ...


class AppLauncher(Protocol):
    """Opens Cubase (:class:`trackwright.launcher.CubaseLauncher`, or a fake in tests)."""

    @property
    def app(self) -> str: ...

    @property
    def launch_timeout(self) -> float: ...

    def is_running(self) -> bool: ...

    def launch(self, project: Path | None = None) -> None: ...

    def project_folders(self) -> list[str]: ...


MIXER: JsonObject = {"scope": "mixer"}
_SLOT_SUFFIX = re.compile(r"-\d+$")


@dataclass(frozen=True, slots=True)
class SoloChange:
    """A solo flag an export changed (TW-1605): which channel and what it was before."""

    channel_id: int
    uid: str
    name: str
    before: bool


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


def converted_value(converted: JsonObject) -> float:
    """``processFromPlain`` of a ``da.convert`` answer (C-15: a missing value is an error with a code)."""
    value = converted.get("processFromPlain")
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TrackwrightError("Cubase did not convert the value", code="NO_UNIT_CONVERSION", details=converted)
    return float(value)


def operation[S: "ServiceBase", **P, R](fn: Callable[Concatenate[S, P], R]) -> Callable[Concatenate[S, P], R]:
    """Mark a public tool method: the script session is pinned for its whole duration.

    Object ids are only meaningful inside one script session. A tool gathers ids over several
    calls; if Cubase reloads the script in between, the bridge renegotiates transparently and a
    later write could carry an id that now names another object. Pinning makes the tool stop with
    ``STALE_SESSION`` before any further write.


    TW-1703 (I-03): it also holds the operation lock, so no other tool changes the selection, cursor or
    locators in the middle of its steps; ``BUSY`` (nothing sent) when another operation runs too long.
    """

    def wrapper(self: S, /, *args: P.args, **kwargs: P.kwargs) -> R:
        with self.operations.hold(fn.__name__), self.pinned_session():
            return fn(self, *args, **kwargs)

    functools.update_wrapper(wrapper, fn)
    return wrapper


def read_operation[S: "ServiceBase", **P, R](fn: Callable[Concatenate[S, P], R]) -> Callable[Concatenate[S, P], R]:
    """Mark a read-only tool method: the session is pinned, but other operations are not waited for.

    A read must not change Cubase's state: any write it attempts fails with ``INTERNAL_ERROR`` (TW-1703).
    """

    def wrapper(self: S, /, *args: P.args, **kwargs: P.kwargs) -> R:
        outer = getattr(self._local, "reading", False)
        self._local.reading = not self.operations.held
        try:
            with self.pinned_session():
                return fn(self, *args, **kwargs)
        finally:
            self._local.reading = outer

    functools.update_wrapper(wrapper, fn)
    return wrapper


class ServiceBase:
    """Base of :class:`trackwright.core.service.CubaseService`; tool groups are mixins on top of it."""

    def __init__(
        self,
        host: HostPort,
        policy: WritePolicy,
        *,
        sleep: Callable[[float], None] = time.sleep,
        settle_timeout: float | None = None,
        timing: Timing | None = None,
        launcher: AppLauncher | None = None,
        exports: ExportFinder | None = None,
        shows_dir: Path | None = None,
        library_folders: list[Path] | None = None,
        operations: OperationLock | None = None,
    ) -> None:
        self.host = host
        self.operations = operations if operations is not None else OperationLock()  # TW-1703
        self._shows_dir = shows_dir  # TW-1607: None = shows/ next to the configuration file
        self._library_folders = list(library_folders or [])  # TW-1620: [library] folders
        self.launcher = launcher
        self.exports: ExportFinder = exports if exports is not None else ExportInspector()
        self.policy = policy
        self._sleep = sleep
        # TW-1722 (X-04): every wait in one place; settle_timeout is a shortcut for timing.settle
        timing = timing or Timing()
        self.timing = timing if settle_timeout is None else replace(timing, settle=settle_timeout)
        self._local = threading.local()
        self._import_baselines: dict[float, tuple[str, list[float]]] = {}  # TW-1403: edges before an import, by uid
        # TW-1605: solo changes made by an export's start phase, undone by its confirm or cancel phase; every start
        # of this server is recorded, also without solo changes, so a confirm knows whether it lost track (TW-1706)
        self._export_solo: dict[float, list[SoloChange]] = {}
        self._speech_memo: dict[tuple[str, int, int], SpeechActivity] = {}  # TW-1615: the voice's regions, one version
        self._speech_lock = threading.Lock()  # TW-1703 (D-19): tools run in several threads
        self._event_cursor: tuple[str | None, int] | None = None  # TW-1722: (script session, last event read)
        self._events_lock = threading.Lock()

    # ------------------------------------------------------------------ host access
    @contextmanager
    def pinned_session(self) -> Iterator[None]:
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

    def project_folder(self) -> tuple[Path | None, str | None]:
        """The open project's folder and, when it is not known, why (C-13: never guess between projects)."""
        folders = self.launcher.project_folders() if self.launcher is not None else []
        if len(folders) == 1:
            return Path(folders[0]), None
        if not folders:
            return None, "the project folder is unknown (Cubase has no audio file of the project open)"
        return None, f"{len(folders)} projects seem to be open ({', '.join(folders)}): the folder is ambiguous"

    def workspace_for_write(self, sub: str) -> tuple[Workspace, Path]:
        """The open project's workspace and its subfolder ``sub``, checked (TW-1707): every tool that writes
        into the workspace comes through here."""
        folder, why = self.project_folder()
        if folder is None:
            raise PreconditionFailedError(
                f"cannot find the workspace: {why}", code="NO_PROJECT_FOLDER", details={"reason": why}
            )
        space = Workspace(folder)
        return space, space.subfolder(sub)

    def protected_overlaps(self, start: float, end: float) -> list[tuple[float, float, str]]:
        """The episode profile's protected ranges that ``start``..``end`` overlaps (TW-1712, D-11). No project
        folder or no profile: none (nothing was protected); an unreadable profile raises BAD_WORKSPACE."""
        folder, _why = self.project_folder()
        if folder is None or not folder.is_dir():
            return []
        space = Workspace(folder)
        profile = space.load_profile() if space.exists else None
        if profile is None:
            return []
        return [(r.start, r.end, r.note) for r in profile.protected if r.start < end and r.end > start]

    def guard_protected(self, start: float, end: float, *, allow: bool, notes: list[str]) -> None:
        """Refuse with PROTECTED_RANGE, or record the user's override in ``notes``."""
        overlaps = self.protected_overlaps(start, end)
        if not overlaps:
            return
        spans = ", ".join(f"{a:g}-{b:g} s" + (f" ({n})" if n else "") for a, b, n in overlaps)
        if not allow:
            raise PreconditionFailedError(
                f"{start:g}-{end:g} s overlaps protected ranges of the episode profile: {spans}; ask the user, "
                "and pass allow_protected only if they agree", code="PROTECTED_RANGE",
                details={"protected": [[a, b] for a, b, _ in overlaps]},
            )  # fmt: skip
        notes.append(f"allow_protected: changed inside the protected ranges {spans}, as the user agreed")

    def wait_until(self, read: Callable[[], T], done: Callable[[T], bool]) -> T:
        """Re-read until ``done`` or the settle timeout (values that arrive through callbacks lag a little)."""
        deadline = time.monotonic() + self.timing.settle
        value = read()
        while not done(value) and time.monotonic() < deadline:
            self._sleep(0.1)
            value = read()
        return value

    # ------------------------------------------------------------------ references
    def ref_for(self, described: JsonObject) -> str:
        return ObjectRef(
            self.session(), int(described["id"]), str(described["type"]), str(described["uniqueName"])
        ).encode()

    # ------------------------------------------------------------------ tracks
    def channels(self) -> list[JsonObject]:
        """Every mixer channel, deduplicated by id (the mixer's last child is a duplicate)."""
        items: list[JsonObject] = []
        offset = 0
        while True:
            page = self.call("da.channels", {"offset": offset, "limit": 32, "tags": list(CHANNEL_TAGS), **MIXER})
            items.extend(page.get("items", []))
            indexes = [i["index"] for i in page.get("items", [])] + [d["index"] for d in page.get("duplicates", [])]
            if not indexes:
                break
            offset = max(indexes) + 1
            if offset >= int(page.get("total", 0)):
                break
        unique: dict[int, JsonObject] = {}
        for item in items:
            unique.setdefault(int(item["id"]), item)
        return list(unique.values())

    def track_info(self, item: JsonObject) -> TrackInfo:
        values: JsonObject = item.get("values") or {}

        def value(tag: int) -> JsonObject | None:
            v = values.get(str(tag))
            # TW-1408 (F-02): Cubase reports a parameter the channel lacks as process -1 (verified)
            return v if isinstance(v, dict) and v.get("process") != -1 else None

        def flag(tag: int) -> bool | None:
            v = value(tag)
            return None if v is None else float(v.get("process") or 0) >= 0.5

        def text(tag: int) -> str | None:
            v = value(tag)
            return None if v is None else str(v.get("display"))

        volume = value(Channel.VOLUME)
        return TrackInfo(
            track=f"uid:{item['uid']}",
            uid=str(item["uid"]),
            name=text(Channel.NAME) or str(item.get("title", "")),
            type=str(item.get("type", "")),
            ref=self.ref_for(item),
            mixer_index=item.get("mixerIndex"),
            selected=bool(flag(Channel.SELECTED)),
            volume=Value(process=volume.get("process"), display=volume.get("display")) if volume else None,
            mute=flag(Channel.MUTE),
            solo=flag(Channel.SOLO),
            input=text(Channel.INPUT),
            output=text(Channel.OUTPUT),
        )

    def resolve_track(self, selector: TrackSelector) -> JsonObject:
        """Return the mixer item of the designated track (with ``values``)."""
        channels = self.channels()
        if selector.kind == "selected":
            base = int(self.call("da.base").get("base", -1))
            if base < 0:
                raise NotFoundError(
                    "no track with a mixer channel is selected (marker and folder tracks have none)",
                    code="NO_SELECTION",
                )
            matches = [c for c in channels if c["id"] == base]
        elif selector.kind == "uid":
            matches = [c for c in channels if c.get("uid") == selector.value]
        else:
            matches = [c for c in channels if self.track_info(c).name == selector.value]
        if not matches:
            raise NotFoundError(
                f"track {selector} not found",
                code="TRACK_NOT_FOUND",
                details={"available": [self.track_info(c).name for c in channels]},
            )
        if len(matches) > 1:
            raise PreconditionFailedError(
                f"{len(matches)} tracks are called {selector.value!r}; use the uid selector",
                code="TRACK_AMBIGUOUS",
                details={"candidates": [f"uid:{m['uid']}" for m in matches]},
            )
        return matches[0]

    # ------------------------------------------------------------------ targets inside a track
    def select_channel(self, channel_id: int) -> None:
        """Select a mixer channel and wait until Cubase reports it as the base (C-22: one helper for all).

        TW-1702 (I-01): when the selection has not landed by the settle timeout, stop with
        ``SELECTION_NOT_APPLIED``; a later command would act on the track selected before.
        """
        self.call("da.param.set", {"id": channel_id, "tag": Channel.SELECTED, "value": 1, **MIXER})
        self.wait_until(lambda: self.call("da.base"), lambda base: base.get("base") == channel_id)
        self.require_selected(channel_id)

    def require_selected(self, channel_id: int) -> None:
        """Stop with ``SELECTION_NOT_APPLIED`` unless ``channel_id`` is Cubase's selected channel now."""
        base = self.call("da.base").get("base")
        if base != channel_id:
            raise VerificationFailedError(
                "Cubase did not select the track in time; nothing was done on it (try again)",
                code="SELECTION_NOT_APPLIED",
                details={"requested": channel_id, "selected": base},
            )

    def cursor_bars(self) -> str:
        """The cursor in the primary (bars) display, or ``""`` when Cubase does not report it."""
        raw = (self.call("transport.get").get("primary") or {}).get("locator")
        return str(raw.get("time", "")) if isinstance(raw, dict) else ""

    def paged(self, op: str, params: JsonObject, page_size: int) -> Iterator[JsonObject]:
        """Every item of a paged DirectAccess listing (``da.children``, ``da.params``), fetched lazily."""
        offset = 0
        while True:
            page = self.call(op, {**params, "offset": offset, "limit": page_size, **MIXER})
            items = page.get("items", [])
            yield from items
            offset += len(items)
            if not items or offset >= int(page.get("total", 0)):
                return

    def children(self, object_id: int) -> list[JsonObject]:
        return list(self.paged("da.children", {"id": object_id}, 50))

    def section(self, track: JsonObject, kind: str) -> JsonObject:
        for child in self.children(int(track["id"])):
            if child.get("type") == kind:
                return child
        raise NotFoundError(f"the track has no {kind} section", details={"track": track.get("title")})

    def insert_slot(self, track: JsonObject, slot: int) -> JsonObject:
        slots = self.children(int(self.section(track, "Inserts")["id"]))
        if not 1 <= slot <= len(slots):
            raise NotFoundError(f"insert slot {slot} does not exist (1..{len(slots)})", code="SLOT_NOT_FOUND")
        return slots[slot - 1]

    def resolve_target(self, track: JsonObject, target: str) -> JsonObject:
        """``channel`` | ``insert:N`` (the plugin in slot N) | ``strip:eq``."""
        spec = target.strip().lower()
        if spec == "channel":
            return track
        if spec.startswith("insert:") and spec[7:].isdigit():
            slot = self.insert_slot(track, int(spec[7:]))
            if not slot.get("children"):
                raise PreconditionFailedError(f"insert slot {spec[7:]} is empty", code="EMPTY_SLOT")
            return self.children(int(slot["id"]))[0]
        if spec == "strip:eq":
            for strip_slot in self.children(int(self.section(track, "Strips")["id"])):
                for child in self.children(int(strip_slot["id"])) if strip_slot.get("children") else []:
                    if child.get("type") == "EQ":
                        return child
            raise NotFoundError("the channel strip has no EQ module", code="EQ_NOT_FOUND")
        raise NotFoundError(f"unknown target {target!r}: use 'channel', 'insert:N' or 'strip:eq'", code="BAD_TARGET")

    # ------------------------------------------------------------------ parameters
    @staticmethod
    def parameter_info(raw: JsonObject) -> ParameterInfo:
        return ParameterInfo(
            tag=int(raw["tag"]),
            title=str(raw.get("title", "")),
            process=raw.get("process"),
            display=raw.get("display"),
            units=raw.get("units"),
            plain=raw.get("plain"),
            value_type=raw.get("valueType"),
            automatable=raw.get("automatable"),
            edit_locked=raw.get("editLock"),
        )

    def write_parameter(self, op: str, params: JsonObject, object_id: int, tag: int) -> JsonObject:
        """Run one parameter write; on timeout read the value back and report it (never retry)."""
        try:
            return self.call(op, params)
        except RequestTimeoutError as exc:
            try:
                exc.details["read_back"] = self.read_parameter(object_id, tag)
            except TrackwrightError as read_error:
                exc.details["read_back_error"] = str(read_error)
            raise

    def read_parameter(self, object_id: int, tag: int) -> JsonObject:
        raw = self.call("da.param.get", {"id": object_id, "tag": tag, **MIXER})
        if not raw.get("title") and raw.get("process") == -1:
            raise NotFoundError(f"parameter {tag} does not exist on this object", code="PARAM_NOT_FOUND")
        return raw

    @staticmethod
    def plugin_uid(unique_name: str) -> str:
        """The plugin's type UID: its unique name without the ``-N`` instance suffix."""
        return _SLOT_SUFFIX.sub("", unique_name)
