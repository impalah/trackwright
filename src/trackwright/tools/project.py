"""Commands (E07), range edits, presets, project settings, save, import, export and launch."""

from __future__ import annotations

from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from trackwright.core.models import (
    CommandOut,
    ExportOut,
    ImportOut,
    LaunchOut,
    PresetStepOut,
    ProjectSettingsOut,
    RangeEditOut,
    SaveOut,
)
from trackwright.core.service import CubaseService
from trackwright.tools.common import (
    DESTRUCTIVE,
    WRITE,
    DryRunArg,
    TimeArg,
    TrackArg,
    run,
)


def register(server: MCPServer, service: CubaseService) -> None:
    @server.tool(annotations=WRITE, description="Marker track, insert a marker at the cursor, or jump between markers.")
    async def cubase_markers(
        action: Literal["add_marker_track", "insert_at_cursor", "locate_prev", "locate_next"],
        dry_run: DryRunArg = True,
    ) -> CommandOut:
        return await run(lambda: service.markers(action, dry_run=dry_run))

    @server.tool(
        annotations=DESTRUCTIVE,
        description="Remove the selected track. expect_selected must match the current selection exactly. A selected "
        "folder or marker track cannot be seen and would be removed too: confirm with the user after the dry run.",
    )
    async def cubase_remove_selected_track(expect_selected: TrackArg, dry_run: DryRunArg = True) -> CommandOut:
        return await run(lambda: service.remove_selected_track(expect_selected, dry_run=dry_run))

    @server.tool(annotations=DESTRUCTIVE, description="Split every event crossing the given locators (all tracks).")
    async def cubase_split_at_locators(
        left: TimeArg,
        right: TimeArg,
        unit: Annotated[Literal["bars", "seconds"], Field(description="how left and right are given")] = "bars",
        dry_run: DryRunArg = True,
    ) -> CommandOut:
        return await run(lambda: service.split_at_locators(left, right, unit=unit, dry_run=dry_run))

    @server.tool(
        annotations=WRITE,
        description="Create an audio/group/folder track with the user's help: 'start' opens Cubase's dialog, "
        "'confirm' checks that the track exists.",
    )
    async def cubase_add_track_interactive(
        phase: Literal["start", "confirm"],
        kind: Literal["audio", "group", "folder"],
        suggested_name: Annotated[str, Field(min_length=1, max_length=64)],
    ) -> CommandOut:
        return await run(lambda: service.add_track_interactive(phase, kind, suggested_name))

    @server.tool(
        annotations=DESTRUCTIVE,
        description="Run a Cubase command from the allow-list (see the tools reference). Advanced: prefer the "
        "dedicated tools; save and track removal are refused here (USE_DEDICATED_TOOL). Commands act on the "
        "Cubase window selection, so they are refused while [writes] allowed_tracks is set. "
        "Reports the observed command class.",
    )
    async def cubase_run_command(
        key: Annotated[str, Field(description="command key, e.g. 'edit.undo' or 'zoom.in'")],
        dry_run: DryRunArg = True,
        force: Annotated[bool, Field(description="fire even if Cubase says it cannot be performed")] = False,
    ) -> CommandOut:
        return await run(lambda: service.run_command(key, dry_run=dry_run, force=force))

    @server.tool(
        annotations=DESTRUCTIVE,
        description="Edit a time range of the project, in seconds (or bars), on EVERY track with events in it "
        "(or, with track and action 'delete', on that track only): "
        "delete (leave a gap), delete_time or cut_time (remove and close the gap), insert_silence, crop. "
        "With verify_track (a track with audio), checks the result by probing its event edges before and after. "
        "Undo in Cubase reverts it. Dry run by default.",
    )
    async def cubase_edit_range(
        start: Annotated[str, Field(description="range start: seconds ('2', '1:30', '0:01:30.250') or bars")],
        end: Annotated[str, Field(description="range end, same unit")],
        action: Annotated[
            Literal["delete", "delete_time", "cut_time", "insert_silence", "crop"],
            Field(description="what to do with the range"),
        ],
        unit: Annotated[Literal["seconds", "bars"], Field(description="unit of start and end")] = "seconds",
        verify_track: Annotated[
            str | None, Field(description="track whose audio edges are probed to verify (recommended)")
        ] = None,
        track: Annotated[
            str | None,
            Field(description="edit ONLY this track (action 'delete' only, e.g. a cough on one microphone)"),
        ] = None,
        allow_protected: Annotated[
            bool, Field(description="edit inside a protected range of the episode profile (the user agreed)")
        ] = False,
        dry_run: DryRunArg = True,
    ) -> RangeEditOut:
        return await run(
            lambda: service.edit_range(
                start, end, action, unit=unit, verify_track=verify_track, track=track,
                allow_protected=allow_protected, dry_run=dry_run,
            )
        )  # fmt: skip

    @server.tool(
        annotations=WRITE,
        description="Step to the next or previous preset of the plugin in an insert slot (opens its editor for the "
        "command). Verified by comparing the plugin's parameters. Presets cannot be chosen or read by name, and a "
        "preset must already be loaded in the plugin. Dry run by default.",
    )
    async def cubase_plugin_preset(
        track: TrackArg,
        slot: Annotated[int, Field(ge=1, le=16, description="insert slot number, 1..insert_slots of cubase_status")],
        direction: Literal["next", "previous"],
        dry_run: DryRunArg = True,
    ) -> PresetStepOut:
        return await run(lambda: service.plugin_preset(track, slot, direction, dry_run=dry_run))

    @server.tool(
        annotations=WRITE,
        description="Change project/transport settings: cycle, metronome, precount, punch in/out, use of pre/post-"
        "roll, click in playback/record (true/false) and click level (0-127). Each one is read back. Dry run by "
        "default. Time signature, tempo track and project setup are not settable here (use cubase_set_tempo).",
    )
    async def cubase_set_project(
        cycle: bool | None = None,
        metronome: bool | None = None,
        precount: bool | None = None,
        punch_in: bool | None = None,
        punch_out: bool | None = None,
        pre_roll: bool | None = None,
        post_roll: bool | None = None,
        click_in_playback: bool | None = None,
        click_in_record: bool | None = None,
        click_level: Annotated[int | None, Field(ge=0, le=127)] = None,
        dry_run: DryRunArg = True,
    ) -> ProjectSettingsOut:
        given = {k: v for k, v in {
            "cycle": cycle, "metronome": metronome, "precount": precount, "punch_in": punch_in,
            "punch_out": punch_out, "pre_roll": pre_roll, "post_roll": post_roll,
            "click_in_playback": click_in_playback, "click_in_record": click_in_record, "click_level": click_level,
        }.items() if v is not None}  # fmt: skip
        return await run(lambda: service.set_project(given, dry_run=dry_run))

    @server.tool(
        annotations=DESTRUCTIVE,
        description="Save the project file, ONLY when the user explicitly asks to save. mode 'save' overwrites "
        "the open .cpr; 'new_version' writes <name>-NN.cpr and Cubase continues on it. Needs [writes] save = "
        "true. Dry run by default: show the plan and ask for confirmation. Verified by the .cpr file dates.",
    )
    async def cubase_save_project(
        mode: Annotated[Literal["save", "new_version"], Field(description="overwrite or save a new version")] = "save",
        dry_run: DryRunArg = True,
    ) -> SaveOut:
        return await run(lambda: service.save_project(mode, dry_run=dry_run))

    @server.tool(
        annotations=WRITE,
        description="Import an audio file with the user, in two phases. 'start' selects the track, puts the "
        "cursor at the position (seconds or bars) and opens Cubase's file selector: the user picks the file "
        "(Cubase does not answer until the selector is closed). 'confirm' (same track, position and file, plus "
        "since) probes the track for the new event edges and lists the copy in the project's Audio folder.",
    )
    async def cubase_import_audio(
        phase: Literal["start", "confirm"],
        track: TrackArg,
        position: Annotated[str, Field(description="where the audio starts: seconds ('0', '1:30') or bars")],
        unit: Annotated[Literal["seconds", "bars"], Field(description="unit of position")] = "seconds",
        file: Annotated[
            str | None, Field(description="path of the file the user will pick (to tell them and check duration)")
        ] = None,
        since: Annotated[float | None, Field(description="confirm: the 'since' returned by start")] = None,
        dry_run: DryRunArg = True,
    ) -> ImportOut:
        return await run(
            lambda: service.import_audio(phase, track, position, unit=unit, file=file, since=since, dry_run=dry_run)
        )

    @server.tool(
        annotations=WRITE,
        description="Export the mix with the user, in two phases. 'start' puts the locators on the range "
        "(seconds or bars; omit start/end for all the audio) and opens Cubase's Export Audio Mixdown dialog: "
        "the user picks the format and exports. 'confirm' (with since and expected_seconds from 'start') finds "
        "the new file in the export folder and checks its duration. Trackwright never exports by itself. "
        "With 'solo' (track selectors) only those tracks are exported: their solo is set and any other solo "
        "cleared during the export, and 'confirm' or 'cancel' (the user closed the dialog) puts every solo back.",
    )
    async def cubase_export_mix(
        phase: Literal["start", "confirm", "cancel"],
        solo: Annotated[
            list[str] | None,
            Field(description="start: export only these tracks (soloed for the export, restored afterwards)"),
        ] = None,
        include_muted: Annotated[
            bool,
            Field(description="start: also solo muted tracks in 'solo' (a soloed track sounds even when muted)"),
        ] = False,
        start: Annotated[str | None, Field(description="range start; omit with end for the whole project")] = None,
        end: Annotated[str | None, Field(description="range end")] = None,
        unit: Annotated[Literal["seconds", "bars"], Field(description="unit of start and end")] = "seconds",
        since: Annotated[float | None, Field(description="confirm: the 'since' returned by start")] = None,
        expected_seconds: Annotated[float | None, Field(description="confirm: the expected duration")] = None,
        folder: Annotated[str | None, Field(description="confirm: export folder if not the proposed one")] = None,
        dry_run: DryRunArg = True,
    ) -> ExportOut:
        return await run(
            lambda: service.export_mix(
                phase, solo=solo, include_muted=include_muted, start=start, end=end, unit=unit, since=since,
                expected_seconds=expected_seconds, folder=folder, dry_run=dry_run,
            )
        )  # fmt: skip

    @server.tool(
        annotations=WRITE,
        description="Open Cubase (optionally with a .cpr project) when it is closed, and wait until the "
        "Trackwright script answers. Never opens a second instance and never closes Cubase. Returns "
        "awaiting_user when Cubase shows a dialog (Steinberg Hub, project choice) that the user must answer.",
    )
    async def cubase_launch(
        project: Annotated[str | None, Field(description="path of a .cpr project to open (optional)")] = None,
        dry_run: DryRunArg = True,
    ) -> LaunchOut:
        return await run(lambda: service.launch_cubase(project, dry_run=dry_run))
