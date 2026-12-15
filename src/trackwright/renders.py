"""Renders (TW-1606): processed audio in ``Trackwright/renders/``, each with its provenance file.

A render is made from a file the user exported (a track alone, between the locators), so its first sample
belongs at the export's range start. The provenance file next to it (``<name>.json``) says where it came from
and where it goes: the source file and its SHA-256, the process and its parameters, the project position,
the track it replaces, and the SHA-256 of the render itself, so a render changed after it was made is caught
before it is imported.

Renders are never overwritten: Cubase may still reference an older one (in the project or its undo history),
so a new render of the same thing gets the next free number (``voice-gain-2.wav``). Written as 32-bit float
WAV at the source's rate and channels, through a temporary file renamed at the end. Nothing here knows about
Cubase: the service checks the policy and finds the workspace.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
import numpy.typing as npt
import soundfile as sf
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from trackwright.analysis.frames import AudioInfo, probe
from trackwright.analysis.reader import decoded
from trackwright.errors import PreconditionFailedError
from trackwright.jsontypes import JsonObject
from trackwright.workspace import FOLDER, OwnedItem, State, Workspace, now

RENDERS = "renders"
SUFFIX = ".wav"
PROVENANCE_SUFFIX = ".json"
FORMAT_VERSION = 1
READ_SECONDS = 10.0
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")
MAX_NAME = 64

Block = npt.NDArray[np.float64]
Process = Callable[[Block], Block]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceInfo(_Model):
    path: str
    sha256: str
    size: int
    seconds: float
    rate: int
    channels: int


class LicenceRecord(_Model):
    """The licence a render was made under (TW-1710): from the library sidecar, or confirmed by the user."""

    title: str
    license: str
    license_url: str = ""
    source: str = ""
    attribution: str = ""
    sidecar: str | None = Field(default=None, description="the sidecar read, when there was a valid one")
    sidecar_sha256: str | None = None
    confirmed_by_user: str | None = Field(default=None, description="the user's confirmation, without a sidecar")


class Provenance(_Model):
    """The ``<name>.json`` next to a render."""

    version: int = FORMAT_VERSION
    file: str = Field(description="the render's file name inside renders/")
    created: datetime
    trackwright: str
    skill: str = Field(min_length=1)
    run: str = Field(min_length=1)
    process: str
    parameters: JsonObject = Field(default_factory=dict)
    position: float = Field(ge=0, description="project seconds of the render's first sample")
    track: str | None = Field(default=None, description="name of the track the render replaces")
    track_uid: str | None = None
    seconds: float
    rate: int
    channels: int
    sha256: str
    peak_dbfs: float | None
    source: SourceInfo
    licence: LicenceRecord | None = Field(default=None, description="for library sounds (clip and bed renders)")


def slug(text: str) -> str:
    """A file-name-safe version of ``text`` (letters, digits, ``.``, ``_``, ``-``)."""
    cleaned = _UNSAFE.sub("-", text).strip("-.")[:MAX_NAME].strip("-.")
    return cleaned or "render"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def provenance_path(render: Path) -> Path:
    return render.with_suffix(PROVENANCE_SUFFIX)


def next_name(folder: Path, base: str) -> str:
    """``<base>.wav`` or the first free ``<base>-N.wav``: an existing render is never replaced."""
    base = slug(base)
    candidate, number = base, 1
    while (folder / f"{candidate}{SUFFIX}").exists() or (folder / f"{candidate}{PROVENANCE_SUFFIX}").exists():
        number += 1
        candidate = f"{base}-{number}"
    return f"{candidate}{SUFFIX}"


def gain(db: float) -> Process:
    factor = 10 ** (db / 20)
    return lambda block: block * factor


def envelope_gain(gain_db: Callable[[npt.NDArray[np.float64]], npt.NDArray[np.float64]], rate: int,
                  origin: float) -> Process:  # fmt: skip
    """A gain that changes over time: ``gain_db`` of the project time of each sample (the file starts at
    ``origin``). The blocks must come in order, as :func:`render_file` gives them."""
    position = 0

    def apply(block: Block) -> Block:
        nonlocal position
        times = origin + (position + np.arange(len(block))) / rate
        position += len(block)
        return block * (10 ** (gain_db(times) / 20))[:, None]

    return apply


def _blocks(path: Path, rate: int) -> Iterator[Block]:
    size = max(1, round(rate * READ_SECONDS))
    try:
        for chunk in sf.blocks(str(path), blocksize=size, dtype="float64", always_2d=True):
            yield np.asarray(chunk, dtype=np.float64)
    except RuntimeError as exc:  # soundfile read errors
        raise PreconditionFailedError(
            f"could not read {path.name} to the end", code="BAD_AUDIO", details={"path": str(path), "reason": str(exc)}
        ) from exc


def publish(tmp: Path, target: Path) -> Path:
    """Give the complete temporary file ``tmp`` its name without ever replacing a file (TW-1708, D-06): a hard
    link fails when the name is taken, and then the next free ``-N`` name is used. Returns the name it got."""
    candidate = target
    for _ in range(1000):
        try:
            os.link(tmp, candidate)
        except FileExistsError:
            candidate = target.parent / next_name(target.parent, target.stem)
            continue
        tmp.unlink(missing_ok=True)
        return candidate
    raise PreconditionFailedError(f"no free name for {target.name}", code="BAD_WORKSPACE")


def _temporary(target: Path, suffix: str = SUFFIX) -> tuple[int, Path]:
    """A temporary file in the target's own folder (the same file system, so the link is cheap and atomic)."""
    fd, tmp = tempfile.mkstemp(prefix=f".{target.name}.", suffix=suffix, dir=target.parent)
    return fd, Path(tmp)


def render_file(source: Path, target: Path, process: Process) -> tuple[AudioInfo, float, Path]:
    """Apply ``process`` block by block from ``source`` to a new 32-bit float WAV at ``target``.

    Returns the source's header, the render's sample peak (linear) and the name it got (``target``, or the next
    free one if ``target`` appeared meanwhile). The file appears only when complete.
    """
    info = probe(source)
    fd, tmp = _temporary(target)
    peak = 0.0
    try:
        with (
            os.fdopen(fd, "wb") as handle,
            sf.SoundFile(
                handle, "w", samplerate=info.rate, channels=info.channels, format="WAV", subtype="FLOAT"
            ) as out,
        ):
            for block in _blocks(source, info.rate):
                processed = process(block)
                peak = max(peak, float(np.abs(processed).max(initial=0.0)))
                out.write(processed.astype(np.float32))
        published = publish(tmp, target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return info, peak, published


def mix_range(sources: list[tuple[Path, float, float]], start: float, end: float) -> tuple[Block, int]:
    """Sum ``(path, project start, gain dB)`` sources over the project range ``start``..``end``: silence where a
    source has no audio, mono sources on both channels. All sources must share one sample rate."""
    rate: int | None = None
    channels = 1
    pieces: list[Block] = []
    for path, origin, gain_db in sources:
        with decoded(path) as readable:
            info = probe(readable)
            if rate is None:
                rate = info.rate
            elif info.rate != rate:
                raise PreconditionFailedError(
                    f"{path.name} is at {info.rate} Hz, the others at {rate} Hz: export them at one rate",
                    code="BAD_AUDIO",
                )
            frames = round((end - start) * rate)
            offset = round((start - origin) * rate)  # where the range starts in this file
            piece = np.zeros((frames, info.channels))
            first, skip = max(0, offset), max(0, -offset)
            if first < info.frames and skip < frames:
                data, _ = sf.read(str(readable), start=first, frames=frames - skip, dtype="float64", always_2d=True)
                piece[skip : skip + len(data)] = data
        pieces.append(piece * 10 ** (gain_db / 20))
        channels = max(channels, info.channels)
    assert rate is not None  # at least one source
    mixed = np.zeros((round((end - start) * rate), channels))
    for piece in pieces:
        mixed += piece if piece.shape[1] == channels else np.repeat(piece[:, :1], channels, axis=1)
    return mixed, rate


SILENT_DBFS = -60.0  # a source quieter than this in a range has nothing to hear there (TW-1615)


def range_level_db(path: Path, origin: float, start: float, end: float) -> float | None:
    """RMS level (dBFS) of ``path`` (its first sample at project time ``origin``) between ``start`` and ``end``;
    None when the file has no audio there at all."""
    data, _ = mix_range([(path, origin, 0.0)], start, end)
    if data.size == 0:
        return None
    rms = float(np.sqrt(np.mean(data**2)))
    return round(20 * np.log10(rms), 1) if rms > 0 else None


def write_audio(target: Path, data: Block, rate: int) -> Path:
    """``data`` as a 32-bit float WAV at ``target`` (or the next free name), which appears only when complete."""
    fd, tmp = _temporary(target)
    try:
        with os.fdopen(fd, "wb") as handle:
            sf.write(handle, data.astype(np.float32), rate, format="WAV", subtype="FLOAT")
        return publish(tmp, target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def write_provenance(render: Path, provenance: Provenance) -> Path:
    """The render's provenance, created exclusively: a provenance already there is never replaced (TW-1708)."""
    path = provenance_path(render)
    fd, tmp = _temporary(path, PROVENANCE_SUFFIX)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(provenance.model_dump_json(indent=2) + "\n")
        os.link(tmp, path)
    except FileExistsError as exc:
        raise PreconditionFailedError(
            f"{path.name} already exists: Trackwright never replaces a provenance",
            code="BAD_WORKSPACE",
            details={"path": str(path)},
        ) from exc
    finally:
        tmp.unlink(missing_ok=True)
    return path


def is_render(path: Path) -> bool:
    """A file in ``…/Trackwright/renders/`` with its provenance file next to it."""
    return (
        path.is_file()
        and path.parent.name == RENDERS
        and path.parent.parent.name == FOLDER
        and provenance_path(path).is_file()
    )


def load_provenance(render: Path) -> Provenance:
    path = provenance_path(render)
    try:
        return Provenance.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, ValidationError) as exc:
        raise PreconditionFailedError(
            f"{path} is not a valid render provenance file",
            code="BAD_RENDER",
            details={"path": str(path), "reason": str(exc)[:500]},
        ) from exc


@dataclass(frozen=True)
class Problem:
    """What no longer matches a provenance (TW-1708, T-16: callers decide by ``code``, never by the words)."""

    code: str
    message: str

    def __str__(self) -> str:
        return self.message


UNUSABLE = frozenset({"RENDER_MISSING", "NAME_MISMATCH", "RENDER_CHANGED"})
"""Problems that make a render unusable; the others (its source gone or changed) are notes."""


def problems(render: Path, provenance: Provenance) -> list[Problem]:
    """What no longer matches the provenance: the render changed, the source changed or is gone."""
    found = []
    if not render.is_file():
        return [Problem("RENDER_MISSING", f"the render {render.name} is missing")]
    if provenance.file != render.name:
        found.append(Problem("NAME_MISMATCH", f"the provenance names {provenance.file}, not {render.name}"))
    if sha256(render) != provenance.sha256:
        found.append(Problem("RENDER_CHANGED", f"{render.name} changed after it was rendered"))
    source = Path(provenance.source.path)
    if not source.is_file():
        found.append(Problem("SOURCE_GONE", f"the source {source.name} is gone (the render itself is still usable)"))
    elif source.stat().st_size != provenance.source.size or sha256(source) != provenance.source.sha256:
        found.append(Problem("SOURCE_CHANGED", f"the source {source.name} changed after the render was made"))
    return found


def renders_of(space: Workspace) -> list[Path]:
    folder = space.subfolder(RENDERS)
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.glob(f"*{SUFFIX}") if not p.name.startswith(".") and is_render(p))


def record_import(space: Workspace, render: Path, provenance: Provenance, track_uid: str, track_name: str) -> State:
    """Record the render and the track it was imported on as the skill's (a re-run finds and replaces them)."""
    with space.locked():  # TW-1709
        state = space.load_state()
        when = now()
        key = f"{RENDERS}/{render.name}"
        state.record(
            OwnedItem(
                kind="render",
                key=key,
                skill=provenance.skill,
                run=provenance.run,
                updated=when,
                details={"track_uid": track_uid, "position": provenance.position},
            )
        )
        state.record(
            OwnedItem(
                kind="track",
                key=track_uid,
                skill=provenance.skill,
                run=provenance.run,
                updated=when,
                details={
                    "name": track_name,
                    "render": key,
                    "replaces": provenance.track,
                    "replaces_uid": provenance.track_uid,
                },
            )
        )
        space.save_state(state)
        return state
