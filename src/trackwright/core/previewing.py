"""Previews (TW-1615): a short mix of exports over a project range, written to ``Trackwright/previews/`` to
listen to outside Cubase; never imported into the project (TW-1723: moved out of ``rendering``)."""

from __future__ import annotations

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from trackwright.core.analyzing import AnalyzingMixin
from trackwright.core.models import PreviewOut
from trackwright.core.rendering import peak_db
from trackwright.core.timefmt import format_seconds, parse_seconds
from trackwright.errors import NotFoundError, PreconditionFailedError
from trackwright.jsontypes import JsonObject
from trackwright.renders import (
    SILENT_DBFS,
    mix_range,
    next_name,
    range_level_db,
    slug,
    write_audio,
)


class PreviewSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file: str
    start: float = Field(default=0.0, ge=0, description="project time of the file's first sample")
    gain_db: float = Field(default=0.0, ge=-60, le=24)


MAX_PREVIEW_SOURCES = 8
MAX_PREVIEW_SECONDS = 120.0
PREVIEWS = "previews"


class PreviewMixin(AnalyzingMixin):
    def preview(
        self,
        sources: list[JsonObject],
        *,
        start: str,
        end: str,
        name: str | None = None,
        skill: str = "manual",
        dry_run: bool = True,
    ) -> PreviewOut:
        """A short mix of exports over a project range, written to ``Trackwright/previews/`` to listen to."""
        self.policy.check_workspace()
        self.policy.check_analysis()
        try:
            parsed = [PreviewSource.model_validate(item) for item in sources]
        except ValidationError as exc:
            raise PreconditionFailedError("not a valid list of sources", code="BAD_REQUEST",
                                          details={"reason": str(exc)[:500]}) from exc  # fmt: skip
        if not 1 <= len(parsed) <= MAX_PREVIEW_SOURCES:
            raise PreconditionFailedError(f"give 1 to {MAX_PREVIEW_SOURCES} sources", code="BAD_REQUEST")
        first, last = parse_seconds(start), parse_seconds(end)
        if first is None or last is None:
            raise PreconditionFailedError("start and end look like '2.5' or '1:30'", code="BAD_TIME")
        if not 0 < last - first <= MAX_PREVIEW_SECONDS:
            raise PreconditionFailedError(f"a preview lasts 0 to {MAX_PREVIEW_SECONDS:.0f} s", code="BAD_REQUEST")
        paths = [self._audio_path(src.file) for src in parsed]
        for path in paths:
            if not path.is_file():
                raise NotFoundError(f"not a file: {path}", code="NOT_FOUND")
        _space, folder = self.workspace_for_write(PREVIEWS)
        base = slug((name or f"preview-{first:.0f}s").removesuffix(".wav"))
        target = folder / next_name(folder, base) if folder.is_dir() else folder / f"{base}.wav"
        names = [f"{p.name} ({src.gain_db:+g} dB)" for p, src in zip(paths, parsed, strict=True)]
        out = PreviewOut(dry_run=dry_run, status="planned", file=str(target), start=format_seconds(first),
                         end=format_seconds(last), seconds=round(last - first, 3), sources=names)  # fmt: skip
        if dry_run:
            return out
        if not folder.is_dir():
            raise PreconditionFailedError("the workspace has no previews/ folder: run cubase_workspace init",
                                          code="NO_WORKSPACE", details={"path": str(folder)})  # fmt: skip
        placed = [(path, src.start, src.gain_db) for path, src in zip(paths, parsed, strict=True)]
        mix, rate = mix_range(placed, first, last)
        out.file = str(write_audio(target, mix, rate))
        out.levels_db = [range_level_db(path, origin, first, last) for path, origin, _ in placed]
        for label, level in zip(names, out.levels_db, strict=True):
            if level is None or level < SILENT_DBFS:
                out.notes.append(f"{label} is silent in this range: the preview does not show it (TW-1615)")
        peak = float(np.abs(mix).max(initial=0.0))
        out.status, out.peak_dbfs = "done", peak_db(peak)
        out.notes.append(f"{skill}: listen to it in the Finder (Quick Look) or any player; it is not in the project")
        if peak > 1.0:
            out.notes.append("the preview peaks above 0 dBFS (32-bit float keeps it; lower the volume to listen)")
        return out
