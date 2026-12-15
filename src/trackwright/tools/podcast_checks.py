"""Podcast measurements and checks: loudness, speech, workspace, profiles, final QC, delivery, transitions,
voice diagnostics and audio analysis."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from trackwright.core.models import (
    AnalysisOut,
    DeliveryPlanOut,
    LoudnessOut,
    ProfileOut,
    QcOut,
    SpeechOut,
    TransitionPlanOut,
    VoiceDiagnosticsOut,
    WorkspaceOut,
)
from trackwright.core.service import CubaseService
from trackwright.tools.common import (
    READ,
    REPORT,
    WRITE,
    DryRunArg,
    run,
)


def register(server: MCPServer, service: CubaseService) -> None:
    @server.tool(
        annotations=READ,
        description="Loudness of an audio file as delivery specifications state it (ITU-R BS.1770 / EBU R128): "
        "integrated loudness (LUFS), momentary and short-term maxima, loudness range (LU), sample peak and true "
        "peak (dBTP, 4x oversampled). WAV, AIFF, FLAC, Ogg, MP3, and AAC through macOS afconvert. Reads the file "
        "only; needs [analysis] enabled.",
    )
    async def cubase_measure_loudness(
        file: Annotated[str, Field(description="absolute path of the audio file")],
    ) -> LoudnessOut:
        return await run(lambda: service.measure_loudness(file))

    @server.tool(
        annotations=READ,
        description="Where a voice track has speech: regions in project seconds from an export of that track alone "
        "(solo it; Cubase Elements exports only Stereo Out). Energy in the speech band (100 Hz-4 kHz) with "
        "hysteresis: starts on_db above the noise floor, lasts while off_db above it; short gaps joined, short "
        "bumps dropped. Never changes the file or the project; with [workspace] enabled it stores the result in "
        "the project's Trackwright/analysis/ cache. Needs [analysis] enabled.",
    )
    async def cubase_detect_speech(
        file: Annotated[str, Field(description="absolute path of the voice track's export")],
        start: Annotated[str, Field(description="project time of the file's first sample (seconds)")] = "0",
        on_db: Annotated[float, Field(ge=0, le=60, description="speech starts this far above the floor")] = 12.0,
        off_db: Annotated[float, Field(ge=0, le=60, description="and lasts while this far above it")] = 6.0,
        hangover: Annotated[float, Field(ge=0, le=2, description="seconds added after each region")] = 0.15,
        merge_gap: Annotated[float, Field(ge=0, le=5, description="gaps shorter than this are joined")] = 0.2,
        min_region: Annotated[float, Field(ge=0, le=5, description="shorter regions are dropped")] = 0.08,
        faint_db: Annotated[
            float, Field(ge=0, le=80, description="fragments this far below the typical speech level are dropped")
        ] = 30.0,
        offset: Annotated[int, Field(ge=0)] = 0,
        limit: Annotated[int, Field(ge=1, le=500)] = 100,
    ) -> SpeechOut:
        return await run(
            lambda: service.detect_speech(
                file, start=start, on_db=on_db, off_db=off_db, hangover=hangover, merge_gap=merge_gap,
                min_region=min_region, faint_db=faint_db, offset=offset, limit=limit,
            )
        )  # fmt: skip

    @server.tool(
        annotations=WRITE,
        description="The Trackwright/ folder inside the open project's folder, where skills keep renders, "
        "previews, analyses, reports, the episode profile (profile.toml) and what they created (state.json). "
        "'status' only reads; 'init' creates the folder and its subfolders (dry run by default; needs "
        "[workspace] enabled). 'record' and 'forget' keep state.json, what each skill created (a plugin slot, a "
        "track, a marker…), so a re-run updates its own items and never the user's (dry run by default; needs "
        "[workspace] enabled). Nothing outside Trackwright/ is written.",
    )
    async def cubase_workspace(
        action: Annotated[
            Literal["status", "init", "record", "forget", "credits"],
            Field(
                description="status (read), init (create), record or forget an item a skill created, credits "
                "(gather the licences recorded into Trackwright/credits.md)"
            ),
        ] = "status",
        kind: Annotated[
            Literal["track", "plugin", "render", "preview", "marker", "automation", "report"] | None,
            Field(description="record/forget: what the item is"),
        ] = None,
        key: Annotated[
            str | None, Field(max_length=256, description="record/forget: a track uid, '<track uid>/slot:N', a path…")
        ] = None,
        skill: Annotated[str | None, Field(max_length=64, description="record: the skill that created it")] = None,
        run_id: Annotated[str | None, Field(max_length=64, description="record: the skill run")] = None,
        details: Annotated[dict[str, Any] | None, Field(description="record: anything the skill needs later")] = None,
        dry_run: DryRunArg = True,
    ) -> WorkspaceOut:
        return await run(
            lambda: service.workspace(
                action, dry_run=dry_run, kind=kind, key=key, skill=skill, run=run_id, details=details
            )
        )

    @server.tool(
        annotations=WRITE,
        description="Show, episode and delivery profiles. 'resolve' (default) merges built-in < show "
        "(~/.config/trackwright/shows/<show>.toml) < episode (Trackwright/profile.toml): settings, where each "
        "came from, protected ranges and the delivery targets. 'shows' lists the show profiles; 'delivery' "
        "lists every delivery profile (Apple, Spotify, YouTube, iVoox… each value with its published source). "
        "'write_show' and 'write_episode' replace a whole profile with 'data' (dry run by default: show the "
        "user 'after' first; needs [workspace] enabled). Track roles go by track name.",
    )
    async def cubase_profile(
        action: Annotated[
            Literal["resolve", "shows", "delivery", "write_show", "write_episode"],
            Field(description="what to do"),
        ] = "resolve",
        show: Annotated[
            str | None, Field(max_length=64, description="show name (default: the one the episode names)")
        ] = None,
        data: Annotated[
            dict[str, Any] | None, Field(description="write_*: the whole profile, as the TOML file's tables")
        ] = None,
        expected_before_sha256: Annotated[
            str | None,
            Field(description="write_*: the dry run's before_sha256; refused with CHANGED if the file changed since"),
        ] = None,
        dry_run: DryRunArg = True,
    ) -> ProfileOut:
        return await run(
            lambda: service.profile(
                action, show=show, data=data, expected_before_sha256=expected_before_sha256, dry_run=dry_run
            )
        )

    @server.tool(
        annotations=REPORT,
        description="Final quality control of an episode file (the delivered file or a fresh export). Never "
        "changes the file or the project; it writes only new files in the workspace (the analysis cache, and the "
        "report with report=true). verdict no_checks means nothing objective was checked (no targets). "
        "Checks against the delivery profiles (default: the profile's delivery.targets): codec, channels, sample "
        "rate, bit rate, file size, integrated loudness and true peak, each with the platform's source; duration "
        "against expected_seconds. Warnings: long pauses, silence at the start or end, level changes between 10 s "
        "sections, samples at full scale. Manual items: what a mixdown cannot show. Moments to listen to, in "
        "project time. report=true also writes JSON and Markdown to Trackwright/reports/ ([workspace] enabled). "
        "Needs [analysis] enabled.",
    )
    async def cubase_final_qc(
        file: Annotated[str, Field(description="absolute path of the file (WAV, MP3, M4A/AAC…)")],
        start: Annotated[str, Field(description="project time of the file's first sample (seconds)")] = "0",
        expected_seconds: Annotated[
            float | None, Field(gt=0, description="duration of the approved range, to check the file against")
        ] = None,
        targets: Annotated[
            list[str] | None, Field(description="delivery profile names; null = the profile's delivery.targets")
        ] = None,
        long_pause_seconds: Annotated[float, Field(gt=0, le=60, description="pauses this long are listed")] = 3.0,
        jump_lu: Annotated[
            float, Field(gt=0, le=30, description="level change between 10 s sections worth a listen")
        ] = 6.0,
        report: Annotated[bool, Field(description="also write the report to Trackwright/reports/")] = False,
    ) -> QcOut:
        return await run(
            lambda: service.final_qc(
                file, start=start, expected_seconds=expected_seconds, targets=targets,
                long_pause_seconds=long_pause_seconds, jump_lu=jump_lu, report=report,
            )
        )  # fmt: skip

    @server.tool(
        annotations=READ,
        description="Plan the delivery of the mix to a delivery profile, read-only: from a master export (WAV, "
        "the whole episode) and the current Stereo Out fader, the fader setting that reaches the target "
        "loudness, the predicted true peak of the delivered format (MP3 adds ~0.8 dB), and whether a limiter "
        "is needed in a post-fader slot (Stereo Out slots 7-8; 1-6 are before the fader), with its threshold. "
        "Warns when the fader's range (+6.02 dB) is not enough or the limiting would be heavy. Apply it with "
        "cubase_set_parameter and cubase_insert_plugin after the user agrees, then export and measure again.",
    )
    async def cubase_delivery_plan(
        file: Annotated[str, Field(description="absolute path of the master export (WAV, whole episode)")],
        target: Annotated[str, Field(description="delivery profile name (cubase_profile action 'delivery')")],
        codec: Annotated[
            str | None, Field(description="format to deliver: mp3, aac, wav; default the profile's first")
        ] = None,
    ) -> DeliveryPlanOut:
        return await run(lambda: service.delivery_plan(file, target, codec=codec))

    @server.tool(
        annotations=READ,
        description="Plan where a stinger (a transition between sections) goes, read-only: in the pause "
        "between speech nearest to 'at' (the voice export, the voice tracks soloed together, placed by "
        "voice_start), starting pre_gap after the last phrase so it is never covered, and checking that its "
        "audible tail (not the file's silence) ends post_gap before the next phrase. When it does not fit it "
        "says by how much and the options: open the pause (insert silence), fade the tail out (cubase_render "
        "process 'clip'), or a shorter stinger. Returns a range to preview with cubase_preview.",
    )
    async def cubase_transition_plan(
        voice_file: Annotated[str, Field(description="absolute path of the voice export")],
        at: Annotated[str, Field(description="about where the transition goes: '754', '12:34' (project time)")],
        stinger_file: Annotated[str, Field(description="absolute path of the stinger (from cubase_library)")],
        voice_start: Annotated[float, Field(ge=0, description="project time of the voice export's start")] = 0.0,
        pre_gap: Annotated[float, Field(ge=0, le=5, description="seconds after the last phrase")] = 0.3,
        post_gap: Annotated[float, Field(ge=0, le=5, description="seconds before the next phrase")] = 0.3,
    ) -> TransitionPlanOut:
        return await run(
            lambda: service.transition_plan(
                voice_file, at, stinger_file, voice_start=voice_start, pre_gap=pre_gap, post_gap=post_gap
            )
        )

    @server.tool(
        annotations=READ,
        description="Diagnose a voice recording, read-only: the export of one voice track alone (start = its "
        "range start). Each finding has detected, severity (none, mild, moderate, strong), a confidence (how "
        "much the data supports it), measures and the times to listen to (project seconds, strongest first): "
        "spectrum (long-term, six bands relative to the whole), hum (50/60 Hz and harmonics in the pauses), "
        "noise (signal-to-noise and colour), plosives (bursts under 80 Hz in speech), clicks (short transients "
        "above 3 kHz), sibilance (5-10 kHz as loud as typical speech), reverb (T60 estimate from phrase ends). "
        "Treats nothing.",
    )
    async def cubase_voice_diagnostics(
        file: Annotated[str, Field(description="absolute path of the export of one voice track alone")],
        start: Annotated[float, Field(ge=0, description="project time of the export's first sample")] = 0.0,
    ) -> VoiceDiagnosticsOut:
        return await run(lambda: service.voice_diagnostics(file, start=start))

    @server.tool(
        annotations=READ,
        description="Analyze an exported audio file: noise floor, levels and the silences longer than "
        "min_seconds, in project seconds. Export first with cubase_export_mix (Cubase Elements exports only "
        "Stereo Out: solo the track to analyze it alone) and pass the file and the range start. Never changes "
        "the file or the project; with [workspace] enabled it stores the result in the project's "
        "Trackwright/analysis/ cache. Needs [analysis] enabled. Levels are the export's (pan law, faders, "
        "inserts): prefer the threshold relative to the noise floor.",
    )
    async def cubase_analyze_audio(
        file: Annotated[str, Field(description="absolute path of the audio file (WAV, AIFF, FLAC, Ogg)")],
        start: Annotated[
            str, Field(description="project time of the file's first sample: the export's range start (seconds)")
        ] = "0",
        min_seconds: Annotated[float, Field(gt=0, le=3600, description="shortest silence reported")] = 2.0,
        above_floor_db: Annotated[
            float, Field(ge=0, le=60, description="threshold = noise floor + this many dB (if threshold_db is null)")
        ] = 10.0,
        threshold_db: Annotated[
            float | None, Field(ge=-120, le=0, description="absolute threshold in dBFS instead of the relative one")
        ] = None,
        padding_seconds: Annotated[
            float, Field(ge=0, le=5, description="kept before and after each silence so words are not cut")
        ] = 0.25,
        merge_gap_seconds: Annotated[
            float,
            Field(
                ge=0,
                le=5,
                description="louder blips shorter than this (a click) do not break a silence; keep it below a syllable",
            ),
        ] = 0.05,
        offset: Annotated[int, Field(ge=0)] = 0,
        limit: Annotated[int, Field(ge=1, le=500)] = 100,
    ) -> AnalysisOut:
        return await run(
            lambda: service.analyze_audio(
                file, start=start, min_seconds=min_seconds, above_floor_db=above_floor_db,
                threshold_db=threshold_db, padding_seconds=padding_seconds,
                merge_gap_seconds=merge_gap_seconds, offset=offset, limit=limit,
            )
        )  # fmt: skip
