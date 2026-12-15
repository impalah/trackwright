"""Render processed audio into the project workspace (TW-1606).

A render is made from an export of a track (``cubase_export_mix`` with ``solo``): Python processes it and
writes ``Trackwright/renders/<name>.wav`` with its provenance; the skill then imports it on a new track at
the export's range start (``cubase_import_audio``, which checks the position against the provenance and
records the track as the skill's) and mutes the original track. Reading the source needs ``[analysis]
enabled``; writing the render needs ``[workspace] enabled`` and an existing workspace. Nothing is sent to
Cubase except, with ``track``, reading that track's name and uid.

Processes: ``gain`` (``gain_db``) and ``duck`` (TW-1614: the music under the voice, from a ``ducking``
specification; see :mod:`trackwright.core.ducking`) and ``bed`` (TW-1617: a music bed of a given length, see
:mod:`trackwright.analysis.music`). Other skills (leveling) add theirs here.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import numpy as np
import soundfile as sf
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from scipy import signal

from trackwright import __version__
from trackwright.analysis import decoded, probe
from trackwright.analysis.leveling import curve_db
from trackwright.analysis.music import (
    BedPlan,
    Curve,
    Loop,
    estimate_tempo,
    features,
    mono,
    plan_bed,
    refine_end,
    render_bed,
    seam_score,
    seam_times,
)
from trackwright.analysis.transitions import render_clip
from trackwright.core.analyzing import AnalyzingMixin
from trackwright.core.ducking import DuckingMixin, DuckingSpec, parse_spec
from trackwright.core.leveling import LevelSpec, gain_curve, level_gains, parse_level
from trackwright.core.models import PreviewOut, RenderItemOut, RenderOut
from trackwright.core.refs import TrackSelector
from trackwright.core.timefmt import format_seconds, parse_seconds
from trackwright.errors import NotFoundError, PreconditionFailedError
from trackwright.jsontypes import JsonObject
from trackwright.library import in_library, licence_of, sidecar_path
from trackwright.renders import (
    RENDERS,
    SILENT_DBFS,
    LicenceRecord,
    Process,
    Provenance,
    SourceInfo,
    envelope_gain,
    gain,
    load_provenance,
    mix_range,
    next_name,
    problems,
    provenance_path,
    range_level_db,
    render_file,
    renders_of,
    sha256,
    slug,
    write_audio,
    write_provenance,
)


class BedSpec(BaseModel):
    """A bed of a given length from a music file (TW-1617): intro, the loop repeated, the ending."""

    model_config = ConfigDict(extra="forbid")

    loop_start: float = Field(ge=0, description="seconds in the music file")
    loop_end: float = Field(gt=0)
    ending_start: float | None = Field(
        default=None, ge=0, description="jump to this ending; null: the last pass carries on to the end of the file"
    )
    target_seconds: float = Field(
        gt=0, le=3 * 3600,
        description="the bed's length; never exceeded (music longer than it is cut there with a fade out)",
    )  # fmt: skip
    crossfade: float = Field(
        default=0.1, ge=0, le=4, description="seconds after every seam: the next piece fades in over the music "
        "that followed the previous one; shorter than the loop",
    )  # fmt: skip
    curve: Curve = Field(
        default="equal_gain",
        description="crossfade curve: equal_gain (no level bump where the loop lines up) or equal_power",
    )
    align: bool = Field(
        default=False, description="line loop_end up with loop_start by correlation (a region the user marked)"
    )
    sample_rate: int | None = Field(
        default=None,
        ge=8000,
        le=192000,
        description="resample the bed to this rate (the project's: Cubase would copy a file at another rate)",
    )
    licence_confirmed: str | None = Field(
        default=None, min_length=1,
        description="for a library file without a valid sidecar: the licence the user confirmed (recorded)",
    )  # fmt: skip


class ClipSpec(BaseModel):
    """A stinger or an effect made ready to place (TW-1619): cut, fades, the project's rate; gain_db applies."""

    model_config = ConfigDict(extra="forbid")

    trim_end: float | None = Field(default=None, gt=0, description="cut at this second of the file")
    fade_in: float = Field(default=0.0, ge=0, le=30)
    fade_out: float = Field(default=0.0, ge=0, le=30, description="ends at the (new) end")
    sample_rate: int | None = Field(default=None, ge=8000, le=192000)
    licence_confirmed: str | None = Field(
        default=None, min_length=1,
        description="for a library file without a valid sidecar: the licence the user confirmed (recorded)",
    )  # fmt: skip


def parse_clip(raw: JsonObject | None) -> ClipSpec:
    try:
        return ClipSpec.model_validate(raw or {})
    except ValidationError as exc:
        raise PreconditionFailedError("not a valid clip", code="BAD_REQUEST",
                                      details={"reason": str(exc)[:500]}) from exc  # fmt: skip


def parse_bed(raw: JsonObject | None) -> BedSpec:
    if raw is None:
        raise PreconditionFailedError("give the bed (loop_start, loop_end, ending_start, target_seconds)",
                                      code="BAD_REQUEST")  # fmt: skip
    try:
        bed = BedSpec.model_validate(raw)
    except ValidationError as exc:
        raise PreconditionFailedError("not a valid bed", code="BAD_REQUEST",
                                      details={"reason": str(exc)[:500]}) from exc  # fmt: skip
    if bed.loop_end <= bed.loop_start:
        raise PreconditionFailedError("loop_end must be after loop_start", code="BAD_REQUEST")
    if bed.ending_start is not None and bed.ending_start < bed.loop_end:
        raise PreconditionFailedError("the ending must start after the loop ends", code="BAD_REQUEST")
    if bed.crossfade >= bed.loop_end - bed.loop_start - 1e-9:  # TW-1714 (A-02)
        raise PreconditionFailedError("the loop must be longer than its crossfade", code="BAD_REQUEST")
    return bed


class PreviewSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file: str
    start: float = Field(default=0.0, ge=0, description="project time of the file's first sample")
    gain_db: float = Field(default=0.0, ge=-60, le=24)


PROCESSES = ("gain", "duck", "bed", "clip", "level")
MAX_PREVIEW_SOURCES = 8
DOUBTFUL_SEAM = 0.5  # TW-1618: under this seam score a bed's seams are pointed out for a listen
MAX_PREVIEW_SECONDS = 120.0
PREVIEWS = "previews"
MAX_GAIN_DB = 40.0


def _peak_db(linear: float) -> float | None:
    return round(20 * math.log10(linear), 2) if linear > 0 else None


def item_out(render: Path, provenance: Provenance, *, check: bool = True) -> RenderItemOut:
    return RenderItemOut(
        file=str(render),
        provenance=str(provenance_path(render)),
        skill=provenance.skill,
        run=provenance.run,
        process=provenance.process,
        parameters=provenance.parameters,
        position=format_seconds(provenance.position),
        position_seconds=provenance.position,
        seconds=provenance.seconds,
        sample_rate=provenance.rate,
        channels=provenance.channels,
        peak_dbfs=provenance.peak_dbfs,
        replaces=provenance.track,
        source=provenance.source.path,
        problems=[p.message for p in problems(render, provenance)] if check else [],
    )


class RenderingMixin(DuckingMixin, AnalyzingMixin):
    def render(
        self,
        action: Literal["render", "list"] = "render",
        *,
        file: str | None = None,
        start: str = "0",
        process: str = "gain",
        gain_db: float = 0.0,
        ducking: JsonObject | None = None,
        bed: JsonObject | None = None,
        clip: JsonObject | None = None,
        level: JsonObject | None = None,
        name: str | None = None,
        track: str | None = None,
        skill: str = "manual",
        run: str | None = None,
        allow_protected: bool = False,
        dry_run: bool = True,
    ) -> RenderOut:
        if action == "list":
            return self._list_renders()
        if action != "render":
            raise PreconditionFailedError("action must be 'render' or 'list'", code="BAD_REQUEST")
        self.policy.check_workspace()  # the permissions first: they are what the user must change
        self.policy.check_analysis()
        self._check_render_request(file, process, gain_db, skill)
        spec = parse_spec(ducking) if process == "duck" else None
        bed_spec = parse_bed(bed) if process == "bed" else None
        clip_spec = parse_clip(clip) if process == "clip" else None
        level_spec = parse_level(level) if process == "level" else None
        whole = bed_spec or clip_spec  # processes that read the whole file
        source = self._audio_path(file or "")
        if not source.is_file():
            raise NotFoundError(f"not a file: {source}", code="NOT_FOUND")
        position = parse_seconds(start)
        if position is None:
            raise PreconditionFailedError("start looks like '2.5', '1:30' or '0:01:30.000'", code="BAD_TIME")
        licence = self._library_licence(source, whole.licence_confirmed) if whole is not None else None
        replaced = self._replaced_track(track)
        space, folder = self.workspace_for_write(RENDERS)
        base = (name.removesuffix(".wav") if name else None) or "-".join(
            p for p in (str(replaced["name"]) if replaced else source.stem, process) if p
        )
        target = folder / next_name(folder, slug(base)) if folder.is_dir() else folder / f"{slug(base)}.wav"
        with decoded(source) as readable:
            info_in = probe(readable)
        self.policy.check_analysis(info_in.seconds)
        run_id = run or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        effect, parameters, duck_notes = self._render_effect(
            spec, gain_db, position, info_in.seconds, info_in.rate, level=level_spec
        )
        bed_plan, out_seconds = None, round(info_in.seconds, 4)
        if bed_spec is not None:
            bed_plan, parameters, duck_notes = self._bed_plan(bed_spec, source, info_in.seconds)
            out_seconds = bed_plan.seconds
        elif clip_spec is not None:
            parameters, out_seconds = self._clip_plan(clip_spec, gain_db, info_in.seconds)
        out_rate = whole.sample_rate if whole is not None else None
        out = RenderOut(action="render", dry_run=dry_run, status="planned", workspace=str(space.path),
                        notes=list(duck_notes))  # fmt: skip
        notes = out.notes
        self._render_guards(process, source, position, out_seconds, level_spec, allow=allow_protected, notes=notes)
        if dry_run:
            out.render = RenderItemOut(
                file=str(target), provenance=str(provenance_path(target)), skill=skill, run=run_id,
                process=process, parameters=parameters, position=format_seconds(position),
                position_seconds=position, seconds=out_seconds, sample_rate=out_rate or info_in.rate,
                channels=info_in.channels, peak_dbfs=None, replaces=replaced["name"] if replaced else None,
                source=str(source),
            )  # fmt: skip
            notes.append("dry run: nothing written; the render is 32-bit float WAV at the source's rate")
            return out
        if not folder.is_dir():
            raise PreconditionFailedError(
                "the workspace has no renders/ folder: create it with cubase_workspace (action 'init')",
                code="NO_WORKSPACE",
                details={"path": str(folder)},
            )
        with decoded(source) as readable:
            source_info = SourceInfo(
                path=str(source), sha256=sha256(source), size=source.stat().st_size,
                seconds=round(info_in.seconds, 6), rate=info_in.rate, channels=info_in.channels,
            )  # fmt: skip
            peak, target = self._write_render(
                readable, target, effect, bed_plan, out_rate=out_rate, clip=clip_spec, gain_db=gain_db
            )
        try:
            self._describe_render(out, target, peak, position, replaced, skill=skill, run_id=run_id, process=process,
                                  parameters=parameters, source_info=source_info, licence=licence)  # fmt: skip
        except BaseException:  # TW-1708: a render without its provenance is never left behind
            target.unlink(missing_ok=True)
            raise
        return out

    def _describe_render(
        self,
        out: RenderOut,
        target: Path,
        peak: float,
        position: float,
        replaced: JsonObject | None,
        *,
        skill: str,
        run_id: str,
        process: str,
        parameters: JsonObject,
        source_info: SourceInfo,
        licence: LicenceRecord | None,
    ) -> None:
        written = probe(target)
        provenance = Provenance(
            file=target.name,
            created=datetime.now(UTC),
            trackwright=__version__,
            skill=skill,
            run=run_id,
            process=process,
            parameters=parameters,
            position=position,
            track=replaced["name"] if replaced else None,
            track_uid=replaced["uid"] if replaced else None,
            seconds=round(written.seconds, 6),
            rate=written.rate,
            channels=written.channels,
            sha256=sha256(target),
            peak_dbfs=_peak_db(peak),
            source=source_info,
            licence=licence,
        )
        write_provenance(target, provenance)
        out.status = "done"
        out.render = item_out(target, provenance, check=False)
        self._after_render(out, target, peak, position, replaced)

    def _render_guards(
        self, process: str, source: Path, position: float, seconds: float, level: LevelSpec | None, *,
        allow: bool, notes: list[str],
    ) -> None:  # fmt: skip
        """TW-1712: protected ranges (duck keeps them up by itself; a bed is music under them), and a level
        object on its own voice file."""
        if process in ("gain", "level", "clip"):
            self.guard_protected(position, position + seconds, allow=allow, notes=notes)
        if level is not None:
            self._check_level_source(level, source, position)

    @staticmethod
    def _check_level_source(spec: LevelSpec, source: Path, position: float) -> None:
        """A level object applies to the voice file it was planned on, placed where it was (TW-1712, D-15)."""
        if spec.voice_start is not None and abs(spec.voice_start - position) > 0.001:
            raise PreconditionFailedError(
                f"the level object was planned with the voice at {spec.voice_start:g} s, not {position:g} s: give "
                "start as in cubase_leveling_plan", code="LEVEL_MISMATCH",
            )  # fmt: skip
        if spec.voice_sha256 is not None and spec.voice_sha256 != sha256(source):
            raise PreconditionFailedError(
                f"the level object was planned on another file than {source.name} (or the file changed since): "
                "plan again with cubase_leveling_plan", code="LEVEL_MISMATCH",
            )  # fmt: skip

    def _library_licence(self, source: Path, confirmed: str | None) -> LicenceRecord | None:
        """A clip or bed of a library sound carries its licence; without a valid sidecar, only the user's explicit
        confirmation lets it through, and it is recorded (TW-1710, D-08). Files outside the library: None."""
        if not in_library(source, self._library_folders):
            return None
        try:
            sidecar, digest = licence_of(source)
        except PreconditionFailedError:
            if confirmed is None:
                raise
            return LicenceRecord(title=source.stem, license=confirmed, confirmed_by_user=confirmed)
        return LicenceRecord(
            title=sidecar.title, license=sidecar.license, license_url=sidecar.license_url, source=sidecar.source,
            attribution=sidecar.attribution, sidecar=str(sidecar_path(source)), sidecar_sha256=digest,
        )  # fmt: skip

    @staticmethod
    def _after_render(out: RenderOut, target: Path, peak: float, position: float, replaced: JsonObject | None) -> None:
        """What the user does next with a written render."""
        if peak > 1.0:
            out.notes.append(
                f"the render peaks at {_peak_db(peak)} dBFS: fine in 32-bit float, but lower a fader before export"
            )
        replaces = f" and mute {replaced['name']!r} (cubase_set_track_mix)" if replaced else ""
        out.instructions = (
            f"Create an audio track for it (cubase_add_track_interactive), then import {target} on that new "
            f"track at {format_seconds(position)} with cubase_import_audio (start, then confirm){replaces}. "
            "In Cubase's import options untick 'Copy file to project folder' (it already is in the project "
            "folder) and do not convert to 24 bit."
        )

    @staticmethod
    def _check_render_request(file: str | None, process: str, gain_db: float, skill: str) -> None:
        if file is None:
            raise PreconditionFailedError("give the file to render from (an export)", code="BAD_REQUEST")
        if process not in PROCESSES:
            raise PreconditionFailedError(
                f"unknown process {process!r}", code="BAD_REQUEST", details={"processes": list(PROCESSES)}
            )
        if abs(gain_db) > MAX_GAIN_DB:
            raise PreconditionFailedError(f"gain_db must be within ±{MAX_GAIN_DB:.0f} dB", code="BAD_REQUEST")
        if not skill.strip():
            raise PreconditionFailedError("skill cannot be empty", code="BAD_REQUEST")

    def _replaced_track(self, track: str | None) -> JsonObject | None:
        """Name and uid of the track a render replaces, when given."""
        if track is None:
            return None
        info = self.track_info(self.resolve_track(TrackSelector.parse(track)))
        return {"name": info.name, "uid": info.uid}

    @staticmethod
    def _bed_plan(bed: BedSpec, source: Path, total: float) -> tuple[BedPlan, JsonObject, list[str]]:
        """Intro, the loop repeated and the ending, as near the target as the loop allows (TW-1617), with the
        seams' places in the bed and the loop's seam score (TW-1618)."""
        if bed.loop_end > total or (bed.ending_start is not None and bed.ending_start >= total):
            raise PreconditionFailedError("the loop or the ending is beyond the end of the file", code="BAD_REQUEST")
        with decoded(source) as readable:
            data, rate = sf.read(str(readable), dtype="float64", always_2d=True)
        x = mono(data)
        loop_end = refine_end(x, rate, bed.loop_start, bed.loop_end) if bed.align else bed.loop_end
        if loop_end > total or loop_end <= bed.loop_start:
            raise PreconditionFailedError("the aligned loop does not fit in the file", code="BAD_REQUEST")
        found = features(x, rate)
        score = seam_score(x, rate, estimate_tempo(x, rate, found), bed.loop_start, loop_end, found)
        try:
            plan = plan_bed(Loop(bed.loop_start, loop_end, 1.0, bed.crossfade), total, bed.target_seconds,
                            ending_start=bed.ending_start, curve=bed.curve)  # fmt: skip
        except ValueError as exc:  # TW-1714: a loop (once aligned) or an ending shorter than the crossfade
            raise PreconditionFailedError(str(exc), code="BAD_REQUEST") from exc
        short = round(bed.target_seconds - plan.seconds, 3)
        parameters: JsonObject = {**bed.model_dump(mode="json"), "loop_end_used": loop_end, "seam_score": score,
                                  "repeats": plan.repeats, "seconds": plan.seconds, "short_by": short,
                                  "fade_out": plan.fade_out,
                                  "seams": seam_times(plan)}  # fmt: skip
        seams = ", ".join(f"{t:g}" for t in seam_times(plan)) or "none"
        notes = [f"{plan.repeats} repeats of the loop: {plan.seconds:g} s, {short:g} s short of the target "
                 f"(no stretch); seams at {seams} s of the bed"]  # fmt: skip
        if plan.fade_out:
            notes = [f"the music is longer than the target even without repeats: cut at {plan.seconds:g} s with a "
                     f"{plan.fade_out:g} s fade out"]  # fmt: skip
        if plan.repeats and loop_end + bed.crossfade > total:
            notes.append("the file ends less than a crossfade after the loop: the seams fade out what is left")
        if bed.align:
            notes.append(f"loop_end lined up with loop_start: {bed.loop_end:g} -> {loop_end:g} s")
        if score is not None and score < DOUBTFUL_SEAM:
            notes.append(f"seam score {score:g}: listen to the seams before using the bed")
        return plan, parameters, notes

    @staticmethod
    def _clip_plan(clip: ClipSpec, gain_db: float, total: float) -> tuple[JsonObject, float]:
        """The clip's parameters for the provenance and its length (TW-1619)."""
        seconds = round(min(total, clip.trim_end) if clip.trim_end is not None else total, 4)
        if clip.fade_in + clip.fade_out > seconds:
            raise PreconditionFailedError("the fades are longer than the clip", code="BAD_REQUEST")
        return {"gain_db": gain_db, **clip.model_dump(mode="json")}, seconds

    @staticmethod
    def _write_render(
        readable: Path,
        target: Path,
        effect: Process,
        bed: BedPlan | None,
        *,
        out_rate: int | None = None,
        clip: ClipSpec | None = None,
        gain_db: float = 0.0,
    ) -> tuple[float, Path]:
        """Write the render; return its sample peak (linear) and the name it got."""
        if bed is None and clip is None:
            _, peak, written = render_file(readable, target, effect)
            return peak, written
        data, rate = sf.read(str(readable), dtype="float64", always_2d=True)  # a bed or a clip is minutes
        if bed is not None:
            rendered = render_bed(data, rate, bed)
        else:
            assert clip is not None
            rendered = render_clip(data, rate, gain_db=gain_db, trim_end=clip.trim_end, fade_in=clip.fade_in,
                                   fade_out=clip.fade_out)  # fmt: skip
        if out_rate is not None and out_rate != rate:  # TW-1618: at the project's rate, imported without a copy
            common = math.gcd(out_rate, rate)
            rendered = signal.resample_poly(rendered, out_rate // common, rate // common, axis=0)
            rate = out_rate
        written = write_audio(target, rendered, rate)
        return float(np.abs(rendered).max(initial=0.0)), written

    def _render_effect(
        self,
        spec: DuckingSpec | None,
        gain_db: float,
        position: float,
        seconds: float,
        rate: int,
        *,
        level: LevelSpec | None = None,
    ) -> tuple[Process, JsonObject, list[str]]:
        """The block function of the process, the parameters recorded in the provenance, and notes."""
        if level is not None:  # TW-1622: the leveling plan's gains over project time
            xs, ys = gain_curve(level_gains(level), level.ramp)
            return envelope_gain(lambda t: curve_db(xs, ys, t), rate, position), level.model_dump(mode="json"), []
        if spec is None:
            return gain(gain_db), {"gain_db": gain_db}, []
        env, regions, protected, notes = self.ducking_envelope(spec, start=position, seconds=seconds)
        parameters: JsonObject = {
            **spec.model_dump(mode="json"),
            "voice_sha256": sha256(Path(spec.voice_file).expanduser()),
            "speech_regions": regions,
            "protected_used": [[a, b] for a, b in protected],
            "ducked_spans": len(env.spans),
            "ducked_seconds": round(env.ducked_seconds, 3),
        }
        return envelope_gain(env.gain_db, rate, position), parameters, notes

    # ------------------------------------------------------------------ previews (TW-1615)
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
        out.status, out.peak_dbfs = "done", _peak_db(peak)
        out.notes.append(f"{skill}: listen to it in the Finder (Quick Look) or any player; it is not in the project")
        if peak > 1.0:
            out.notes.append("the preview peaks above 0 dBFS (32-bit float keeps it; lower the volume to listen)")
        return out

    def _list_renders(self) -> RenderOut:
        space, _folder = self.workspace_for_write(RENDERS)
        state = space.load_state()
        out = RenderOut(action="list", dry_run=True, status="listed", workspace=str(space.path))
        for render in renders_of(space):
            try:
                provenance = load_provenance(render)
            except PreconditionFailedError as exc:  # TW-1707: one broken render does not hide the others
                out.notes.append(f"{render.name}: {exc} ({exc.details.get('reason', '')})")
                continue
            item = item_out(render, provenance)
            owned = state.find("render", f"{RENDERS}/{render.name}")
            uid = owned.details.get("track_uid") if owned is not None else None
            if isinstance(uid, str):
                item.imported_on = uid
                item.track_present = self._uid_present(uid)
            out.renders.append(item)
        if not out.renders:
            out.notes.append("no renders in the workspace")
        return out

    def _uid_present(self, uid: str) -> bool:
        try:
            self.resolve_track(TrackSelector.parse(f"uid:{uid}"))
        except NotFoundError:
            return False
        return True
