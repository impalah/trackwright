"""Podcast plans and renders: leveling, effects, ducking, previews, music beds, the licensed library and renders."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from trackwright.core.models import (
    DuckingPlanOut,
    EffectPlanOut,
    LevelingPlanOut,
    LibraryOut,
    MusicAnalysisOut,
    PreviewOut,
    RenderOut,
)
from trackwright.core.service import CubaseService
from trackwright.tools.common import (
    READ,
    WRITE,
    DryRunArg,
    run,
)


def register(server: MCPServer, service: CubaseService) -> None:
    @server.tool(
        annotations=READ,
        description="Plan the leveling of the voices, read-only. Each voice is an export of one voice track "
        "alone (file, start = its range start, name). Speech-gated loudness (BS.1770, over speech only) per "
        "voice and per segment (phrases joined over pauses shorter than join_gap: an intervention). Each voice "
        "is brought towards the target (default: the median voice); a segment straying more than tolerance_db "
        "from its voice is brought back by the excess only; nothing changes inside a segment (whispers, laughs "
        "and emphasis keep their shape), segments shorter than min_segment get only the voice's gain, every "
        "gain is bounded by max_gain_db and ramps in the pauses. Returns per voice the segments (paged), the "
        "fragments to compare and the 'level' object for cubase_render (process 'level').",
    )
    async def cubase_leveling_plan(
        voices: Annotated[list[dict[str, Any]], Field(description="[{file, start, name}]: one export per voice track")],
        target_lufs: Annotated[
            float | None, Field(ge=-40, le=-5, description="speech loudness to reach (default: the median voice)")
        ] = None,
        max_gain_db: Annotated[float, Field(gt=0, le=12, description="bound of any gain")] = 6.0,
        tolerance_db: Annotated[float, Field(ge=0, le=12, description="deviation left alone")] = 2.0,
        join_gap: Annotated[float, Field(gt=0, le=10, description="pauses joined into one segment")] = 1.5,
        min_segment: Annotated[float, Field(ge=0, le=60, description="shorter segments: voice gain only")] = 3.0,
        ramp: Annotated[float, Field(ge=0, le=2, description="gain changes, in the pauses")] = 0.2,
        offset: Annotated[int, Field(ge=0)] = 0,
        limit: Annotated[int, Field(ge=1, le=500)] = 100,
    ) -> LevelingPlanOut:
        return await run(
            lambda: service.leveling_plan(
                voices, target_lufs=target_lufs, max_gain_db=max_gain_db, tolerance_db=tolerance_db,
                join_gap=join_gap, min_segment=min_segment, ramp=ramp, offset=offset, limit=limit,
            )
        )  # fmt: skip

    @server.tool(
        annotations=READ,
        description="Plan a sound effect at the point the user approved, read-only: where its sound ends (its "
        "audible length, not the file's), the speech it lands on (with the voice export, placed by "
        "voice_start), the effects of podcast-sound-effects it would overlap (same track: the events overlap), "
        "its level where it sounds, the voice's typical level, and the gain_db for cubase_render (process "
        "'clip') that puts it relative_db from the voice (starting values: -12 dB under speech, -3 dB in a "
        "pause; the preview decides). Returns a range to preview.",
    )
    async def cubase_effect_plan(
        effect_file: Annotated[str, Field(description="absolute path of the effect (from cubase_library)")],
        at: Annotated[str, Field(description="where it goes, as approved: '754', '12:34' (project time)")],
        voice_file: Annotated[str | None, Field(description="absolute path of the voice export")] = None,
        voice_start: Annotated[float, Field(ge=0, description="project time of the voice export's start")] = 0.0,
        relative_db: Annotated[
            float | None, Field(ge=-40, le=12, description="its level against the voice (default by context)")
        ] = None,
    ) -> EffectPlanOut:
        return await run(
            lambda: service.effect_plan(
                effect_file, at, voice_file=voice_file, voice_start=voice_start, relative_db=relative_db
            )
        )

    @server.tool(
        annotations=READ,
        description="Plan the ducking of the music under the voice, read-only: speech regions from the voice "
        "export (the voice tracks soloed together, placed by voice_start), joined over pauses shorter than "
        "merge_gap, held after the last word, never re-raised for a short gap, kept up in the episode "
        "profile's protected ranges and in 'free' overrides. Returns the ducked spans (paged) with their depth "
        "and ramps, and the moments to preview; with 'previous' (the plan before an edit) the spans the edit "
        "changes. The same ducking object renders the music with cubase_render (process 'duck'). Defaults: "
        "-10 dB, pre_roll 0.25 s, hold 0.8 s, recovery 1.2 s, merge_gap 0.9 s (starting values, not norms).",
    )
    async def cubase_ducking_plan(
        ducking: Annotated[
            dict[str, Any],
            Field(
                description="voice_file (absolute), voice_start, attenuation_db, pre_roll, hold, recovery, "
                "merge_gap, overrides [{start, end, mode: hold|free|depth, depth_db, note}], use_protected"
            ),
        ],
        music_start: Annotated[str, Field(description="project time of the music export's first sample")] = "0",
        music_seconds: Annotated[
            float | None, Field(gt=0, description="length of the music export: spans are cut to it")
        ] = None,
        music_file: Annotated[
            str | None, Field(description="the music export: moments are kept only where the music has sound")
        ] = None,
        previous: Annotated[
            dict[str, Any] | None,
            Field(description="the plan before an edit: 'changed' then lists the spans the edit changes"),
        ] = None,
        offset: Annotated[int, Field(ge=0)] = 0,
        limit: Annotated[int, Field(ge=1, le=500)] = 100,
    ) -> DuckingPlanOut:
        return await run(
            lambda: service.ducking_plan(
                ducking, music_start=music_start, music_seconds=music_seconds, music_file=music_file,
                previous=previous, offset=offset, limit=limit,
            )
        )  # fmt: skip

    @server.tool(
        annotations=WRITE,
        description="A short preview to listen to before changing the project: up to 8 exports (each placed by "
        "its project start, with a gain), mixed over a project range of up to 120 s and written as a 32-bit "
        "float WAV to Trackwright/previews/ (never overwriting). For example the voice export plus the ducked "
        "music around a first word. Dry run by default; needs [analysis] and [workspace] enabled. The user "
        "listens to the file outside Cubase.",
    )
    async def cubase_preview(
        sources: Annotated[
            list[dict[str, Any]],
            Field(description="[{file (absolute), start (project seconds of its first sample), gain_db}]"),
        ],
        start: Annotated[str, Field(description="project time where the preview starts (seconds)")],
        end: Annotated[str, Field(description="project time where it ends")],
        name: Annotated[str | None, Field(max_length=64, description="file name")] = None,
        skill: Annotated[str, Field(min_length=1, max_length=64)] = "manual",
        dry_run: DryRunArg = True,
    ) -> PreviewOut:
        return await run(
            lambda: service.preview(sources, start=start, end=end, name=name, skill=skill, dry_run=dry_run)
        )

    @server.tool(
        annotations=READ,
        description="Analyze a music file for a bed, read-only: tempo (BPM, with a confidence: ambient music may "
        "have no usable beat), loop candidates before the ending (whole bars, the seam where the music agrees "
        "with itself best, its end lined up by correlation, a score in timbre and harmony, a half-beat "
        "crossfade), and the ending (where the last "
        "phrase starts and where the level falls for good). A bed of a given length is then rendered with "
        "cubase_render (process 'bed'), never time-stretched. Needs [analysis] enabled.",
    )
    async def cubase_music_analysis(
        file: Annotated[str, Field(description="absolute path of the music file")],
        top: Annotated[int, Field(ge=1, le=20, description="loop candidates to return")] = 5,
    ) -> MusicAnalysisOut:
        return await run(lambda: service.music_analysis(file, top=top))

    @server.tool(
        annotations=READ,
        description="The user's licensed audio library ([library] folders): music, stingers, effects, ambience. "
        "'search' finds licensed sounds by words (title, tags, file name), kind, an allowed use (e.g. podcast) "
        "and length; each comes with its licence, source and the attribution to credit. 'check' lists the "
        "sounds left out (no <file>.toml sidecar, or no licence in it) and sidecars without their sound. A "
        "sound without a licence is never offered; nothing is ever downloaded.",
    )
    async def cubase_library(
        action: Annotated[Literal["search", "check"], Field(description="search (default) or check")] = "search",
        query: Annotated[str, Field(max_length=200, description="words, all of which must match")] = "",
        kind: Annotated[
            Literal["music", "stinger", "effect", "ambience", "voice", "other"] | None, Field(description="kind")
        ] = None,
        use: Annotated[str | None, Field(max_length=64, description="an allowed use, e.g. podcast")] = None,
        min_seconds: Annotated[float | None, Field(ge=0)] = None,
        max_seconds: Annotated[float | None, Field(gt=0)] = None,
        offset: Annotated[int, Field(ge=0)] = 0,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> LibraryOut:
        return await run(
            lambda: service.library(
                action, query=query, kind=kind, use=use, min_seconds=min_seconds, max_seconds=max_seconds,
                offset=offset, limit=limit,
            )
        )  # fmt: skip

    @server.tool(
        annotations=WRITE,
        description="Processed audio for the project, written to Trackwright/renders/ with a provenance file "
        "(.json: source and its hash, process, project position, the track it replaces). 'render' reads an "
        "export (cubase_export_mix with solo) and writes a 32-bit float WAV, never overwriting an earlier "
        "render; dry run by default; needs [analysis] and [workspace] enabled. Then import it on a new track at "
        "the given position with cubase_import_audio, which checks the position and records the track in "
        "state.json, and mute the original. 'list' shows the renders, where they were imported and whether "
        "the render or its source changed. Processes: gain (gain_db); duck (the music ducked under the voice, "
        "from a ducking specification: see cubase_ducking_plan); bed (a music bed of a given length: intro, the "
        "loop repeated, the ending, never stretched; see cubase_music_analysis).",
    )
    async def cubase_render(
        action: Annotated[Literal["render", "list"], Field(description="render (write) or list (read)")] = "render",
        file: Annotated[str | None, Field(description="render: absolute path of the export to process")] = None,
        start: Annotated[str, Field(description="project time of the export's first sample (seconds)")] = "0",
        process: Annotated[
            Literal["gain", "duck", "bed", "clip", "level"], Field(description="what to do to the audio")
        ] = "gain",
        gain_db: Annotated[float, Field(ge=-40, le=40, description="gain: dB to apply")] = 0.0,
        bed: Annotated[
            dict[str, Any] | None,
            Field(
                description="bed: loop_start, loop_end, ending_start (seconds in the music file, from "
                "cubase_music_analysis or the user), target_seconds, crossfade (default 0.1 s, shorter than the "
                "loop), curve (equal_gain or equal_power), align (line a "
                "marked loop's end up with its start), sample_rate (the project's, so Cubase imports it without "
                "a copy)"
            ),
        ] = None,
        clip: Annotated[
            dict[str, Any] | None,
            Field(
                description="clip (a stinger or an effect to place): trim_end (cut at this second), fade_in, "
                "fade_out (ends at the new end), sample_rate (the project's); gain_db applies"
            ),
        ] = None,
        level: Annotated[
            dict[str, Any] | None,
            Field(description="level: a voice's 'level' object from cubase_leveling_plan (gains, ramp)"),
        ] = None,
        ducking: Annotated[
            dict[str, Any] | None,
            Field(
                description="duck: voice_file and voice_start (the voice tracks' export), attenuation_db, "
                "pre_roll, hold, recovery, merge_gap (seconds), overrides [{start, end, mode: hold|free|depth, "
                "depth_db}], use_protected; see cubase_ducking_plan"
            ),
        ] = None,
        name: Annotated[
            str | None, Field(max_length=64, description="file name (default: <track or source>-<process>)")
        ] = None,
        track: Annotated[
            str | None, Field(description="the track the render replaces (selector), to mute after the import")
        ] = None,
        skill: Annotated[str, Field(min_length=1, max_length=64, description="the skill that renders")] = "manual",
        run_id: Annotated[str | None, Field(max_length=64, description="identifier of the skill run")] = None,
        allow_protected: Annotated[
            bool, Field(description="gain, level, clip: render over a protected range (the user agreed)")
        ] = False,
        dry_run: DryRunArg = True,
    ) -> RenderOut:
        return await run(
            lambda: service.render(
                action, file=file, start=start, process=process, gain_db=gain_db, ducking=ducking, bed=bed,
                clip=clip, level=level, name=name, track=track, skill=skill, run=run_id,
                allow_protected=allow_protected, dry_run=dry_run,
            )
        )  # fmt: skip
