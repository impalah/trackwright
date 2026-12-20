# E17 — Second quality remediation

**English** · [Español](E17-quality-remediation-2.es.md)

**Epic status: pending.** Origin: the code-quality review of 2026-12-15, with every finding, its evidence and its location in [`docs/quality-review-2026-12-15.md`](../quality-review-2026-12-15.md). Finding IDs (A-, D-, I-, S-, F-, T-, X-, R-xx) refer to that document, not to the first review.

**Order:** five phases, by risk. Inside a phase, issues are listed in the order they should be done.

| Phase | Issues | Why first | Effort |
|---|---|---|---|
| 1. Writes land where they should | TW-1701 to TW-1706 | an edit on the wrong track or range, reported as verified, is the worst thing Trackwright can do to a user's project | ~6–8 days |
| 2. Files stay in the project, results tell the truth | TW-1707 to TW-1713 | writes outside the project, overwritten files, licences and QC verdicts that are not true | ~6–8 days |
| 3. Audio analysis correctness | TW-1714 to TW-1717 | wrong beds, a server hang, drifting times, corrupted measurements | ~5–6 days |
| 4. Tests and mutation testing | TW-1718 to TW-1721 | make the suite catch these classes of bug from now on | ~4–5 days |
| 5. Maintainability and infrastructure | TW-1722 to TW-1724 | structure and small fixes; no user-visible bug | ~5–8 days |

Phases 1 and 2 should be released before the release of E16 (TW-1634): the podcast skills drive destructive edits and write files on the strength of these tools.

**Rules for the whole epic:**
- Every fix starts with a test that fails before the fix. Most findings come with a probe in the review that can become that test.
- Behaviour that depends on Cubase's timing (selection, cursor, locators, automation, export) is first reproduced in the simulator with the lag options of TW-1702, then checked in Cubase on the test project and recorded in the verification log. Nothing is declared verified against Cubase without a recorded run.
- Changes to the Cubase script bump `SCRIPT_VERSION` and need the user's permission to install it (destination, content and replaced file), a Cubase restart and verification in Cubase. The script changes of this epic are grouped in TW-1705.
- Versions stay on 0.5.x. Prefer additive schema changes; a change that breaks MCP clients (for example a required argument) is recorded as a decision in its issue, with a changelog note, after asking the user.
- Documentation in English and Spanish, updated together; every new error code and tool behaviour goes into the tools chapter.

## Phase 1 — Writes land where they should

### TW-1701 Contract test: every tool forwards its arguments

- **Status:** done (2026-12-15): `tests/contract/test_tool_forwarding_tw1701.py`. A spy service binds every recorded call to the real method's signature; each tool is called with values distinct per argument, an argument with the same name must arrive unchanged and any other must change the call; `dry_run` reaches the service as the schema default (true, except `cubase_set_position` by TW-1401's decision) and as false when given. `server.py` at 100 %. Checked by hand that it fails on `dry_run=False` in `cubase_plugin_preset` and `cubase_preview`, on `start`/`end` swapped in `cubase_track_edges`, on `offset`/`limit` swapped and on a dropped `top`. Point 4 (no read-only tool writes files) moves to TW-1711, which decides the annotation of `cubase_final_qc`
- **Priority:** 1 (first: it is the safety net for the rest of the epic)
- **Findings:** T-01; the annotation part of D-12.
- **Scope:**
  1. A spy that replaces `CubaseService` and records the method called and its keyword arguments.
  2. One parametrised test over every registered tool: call it through the MCP client with distinctive values and check that every argument reaches the service under its name.
  3. Every tool that modifies the project or writes files, called without `dry_run`, receives `dry_run=True`.
  4. No tool annotated read-only can write a file in the project (list the exceptions on purpose, such as the analysis cache, until TW-1711 decides).
- **Acceptance:** `server.py` at 100 % line coverage; replacing `dry_run=dry_run` with `False` in any wrapper fails the test.
- **Effort:** S.

### TW-1702 Verified selection, cursor and locators

- **Status:** done in code (2026-12-15); verification in Cubase pending (needs the test project). `FakeCubase.lag(kind, calls, times)` delays the next selection, cursor or locator changes (`math.inf`: never); `select_channel` and the new `require_selected` stop with `SELECTION_NOT_APPLIED`; `_move_cursor_seconds` (and the new `_move_cursor_bars`) with `CURSOR_NOT_MOVED`, except where the cursor is only put back or its position is reported (`check=False`); `_set_locator_seconds` and the new `require_locators` with `LOCATOR_NOT_SET`. A single-track delete checks the selection before probing, splitting, selecting and deleting; a range edit checks that the locators enclose the range and are unchanged right before the command. `settle_timeout` stays a constructor argument until TW-1722's `Timing`. Tests in `tests/unit/test_gui_verification_tw1702.py` (the review's probes p05 and p06, a selection changed between split and delete, locators moved before the edit, split, export, `set_position`)
- **Priority:** 1
- **Findings:** I-01, I-02, F-02; the `settle_timeout` part of X-04.
- **Scope:**
  1. Simulator: lag and failure options (`lag_selection`, `lag_cursor`, `lag_locators`, `drop_next(op)`), off by default.
  2. `select_channel` raises `SELECTION_NOT_APPLIED` when the base channel is not the requested one after the wait.
  3. `_move_cursor_seconds` and `_set_locator_seconds` raise `CURSOR_NOT_MOVED` / `LOCATOR_NOT_SET` when the target is missed (within the display's resolution).
  4. Before every destructive command (`_delete_round`, *Select in Loop*, split, import landing), check again that the selection and locators are the expected ones; otherwise stop before the command.
  5. `settle_timeout` becomes a named setting (shared with TW-1722's `Timing`).
- **Tests:** the review's probes p05 and p06 as unit tests with the lag options: a single-track delete with a lagging selection refuses and touches no track (also with `allowed_tracks`); a range edit with a lagging cursor or locator refuses before deleting; `split_at_locators`, export and `set_position` likewise.
- **Verification in Cubase:** single-track and all-track range edits on the test project still work, with the new checks, on a normal and a slow project; recorded in the verification log.
- **Effort:** M.

### TW-1703 One operation at a time

- **Status:** done (2026-12-15): `core/locking.py` (`OperationLock`: a re-entrant process lock plus `flock` on `operations.lock` in the socket folder, so several MCP servers on one bridge also take turns; `BUSY` with `outcome: not_executed` after 10 s, before anything is sent). `@operation` holds it; the pure reads (`status`, the listings, parameter reads, transport, changes, project) use the new `@read_operation`, which does not wait and refuses any write with `INTERNAL_ERROR`. `FakeCubase.call` and the speech memo are thread-safe. Tests in `tests/unit/test_operation_lock_tw1703.py`; the review's probe p07 fails 3 of 3 times with the lock removed
- **Priority:** 1
- **Findings:** I-03, F-06, D-19.
- **Scope:**
  1. A process-level re-entrant lock taken by `@operation` for every tool that touches selection, cursor, locators, the edit tool, automation, solo or the transport.
  2. Across processes (several MCP clients on one bridge): a lock file in the socket folder held for the duration of an operation, or a lease in the bridge; the decision is recorded in this issue.
  3. A tool that cannot take the lock within its budget answers `BUSY` without sending anything.
  4. Thread safety of `FakeCubase.call` and of the speech memo in `core/ducking.py`.
- **Tests:** the review's probe p07 (a selecting loop in parallel with `edit_range`) never deletes on the wrong track; two processes cannot interleave operations.
- **Effort:** M.

### TW-1704 Cleanup that neither stops early nor hides the error

- **Status:** done in code (2026-12-15); the interrupted recording in Cubase is still to be checked. `restoring()` and `Cleanup` in `core/base.py`: every step runs, failures go to the original error's `details.cleanup_errors` or become `CLEANUP_FAILED`. `record_automation` stops the transport first (through `session_free()`, so also after a script reload), releases a touch that was attempted even when its answer timed out, then restores Write and Read; `_verify`, range edits, `track_edges`, `set_position` and `split_at_locators` use the same helper. The bridge client marks a write whose connection broke or closed unanswered with `outcome: unknown`. Tests in `tests/unit/test_cleanup_tw1704.py` (probe p04, a reload while recording, a destructive TIMEOUT kept over a cleanup error)
- **Priority:** 1
- **Findings:** I-04, I-05, I-08.
- **Scope:**
  1. A `cleanup()` helper: runs each step on its own, collects `TrackwrightError` into `details.cleanup_errors` and always re-raises the original error, keeping its `outcome`.
  2. `record_automation`: stop the transport first; always send `touch:false` once a touch was attempted; then the flags; `transport.stop` allowed under a stale session.
  3. Use the helper in the `finally` blocks of `ranges`, `writing` and `commanding`.
  4. Bridge: a write that fails without a timeout ("closed the connection", `OSError` after `sendall`) carries `op` and `outcome: unknown`.
- **Tests:** the review's probe p04 (a timeout on each cleanup step leaves playback stopped and nothing touched); a cleanup error does not replace a destructive command's TIMEOUT.
- **Verification in Cubase:** a recording interrupted on purpose leaves the transport stopped and Write off.
- **Effort:** S.

### TW-1705 Script: expiring requests and safe touches

- **Status:** done in code (2026-12-15), script **1.6.2**; installing it in Cubase (with the user's permission) and checking it there are pending. Every request carries `ttl` (the time its caller still waits, `make_request(ttl_ms=...)`); the script answers `EXPIRED` (counted in `status.expired`) for a queued request older than that, and the host reports it with `outcome: not_executed`; scripts before 1.6.2 ignore the field. `auto.control` validates the value before touching; `transport.stop` through `cmd.run` and the page's deactivation release every touched control. The script's reassembler now mirrors `protocol.Reassembler` (a stray frame is dropped, the oldest assembly makes room). The node harness gained a movable clock (`advance`). Tests in `tests/script/test_script_safety_tw1705.py` (each fails against script 1.6.1) and `tests/unit/test_host.py`. S-04 (a cost-weighted idle budget) left out: suspected only, no evidence of a stall
- **Priority:** 1
- **Findings:** S-01, S-02, S-03; S-04 if cheap.
- **Scope:**
  1. Write requests carry a `ttl_ms`; the script stamps their arrival and answers `EXPIRED` (not executed) for older ones; Python maps it to `outcome: not_executed`.
  2. `auto.control` validates the value before touching; every touched control is released on `transport.stop` and in `mOnDeactivate`.
  3. The script's reassembler mirrors `protocol.Reassembler` (a stray frame does not delete a legitimate assembly; the oldest assembly is dropped when the table is full).
  4. Optional: an idle budget weighted by op cost.
  5. Next script version; conformance cases for the new answers.
- **Tests:** node tests of each case; Python tests of the `EXPIRED` mapping.
- **Verification in Cubase:** after the user installs the script (with permission) and restarts Cubase: a write queued while the file picker is open expires instead of running late; an invalid automation value leaves the control untouched.
- **Effort:** S–M.

### TW-1706 Export keeps its solo state across phases

- **Status:** done in code (2026-12-15); checking an early confirm and a reload in Cubase is pending. The restore finds each track by uid (I-06) and reports a track that is gone; every start is remembered, also without solo changes, so a confirm for an unknown start says so in `notes` (`verified` keeps checking the duration); a confirm that does not find the file keeps the solos (D-03); remembered starts are bounded (32, 24 h) and `session_changes` is a bounded deque (I-11); the import baseline is matched by uid too. Tests in `tests/unit/test_export_state_tw1706.py`, and `test_export_solo_tw1605.py` updated to the new early-confirm behaviour
- **Priority:** 1
- **Findings:** D-03, I-06, I-11.
- **Scope:**
  1. `confirm` with no file found keeps the solo record and restores nothing; restoring happens when the files are found, or on `cancel`.
  2. Solo changes are stored with the session and the track uid; on restore, the channel is resolved again by uid, or the tool refuses with `STALE_SESSION` and lists the solos to restore by hand.
  3. The solo plan is persisted (in the workspace when it exists, otherwise returned to the caller) so a server restart does not lose it; a `confirm` without a record adds a note and does not claim `verified` when solos may have changed.
  4. Bounded and time-limited in-memory state (`session_changes`, `_import_baselines`, `_export_solo`).
- **Tests:** the review's probes p2 (an early confirm, then a real one) and p09 (start, script reload, cancel).
- **Verification in Cubase:** a stem export with an early confirm restores the solos only when the file appears.
- **Effort:** M.

## Phase 2 — Files stay in the project, results tell the truth

### TW-1707 One checked way into the workspace

- **Status:** done (2026-12-15). `Workspace.subfolder()` and `workspace_for_write()` are the one way renders, previews, the analysis cache and QC reports reach their folder; a linked `Trackwright/` gives `NO_WORKSPACE` (the analysis then runs without a cache), a linked subfolder `BAD_WORKSPACE`. Profiles and credits already went through `_require()`/`file()`, and imports only record renders whose folder is the workspace's. QC reports take the next name instead of replacing one (exclusive creation); `_earlier_effects` reads keys through `space.file()`; non-UTF-8 and unreadable files give `BAD_WORKSPACE`/`BAD_PROFILE`; `render list` reports a broken provenance in `notes` and lists the rest. Tests in `tests/unit/test_workspace_writes_tw1707.py`
- **Priority:** 2
- **Findings:** D-01, D-02, D-17, D-16; the workspace part of D-21.
- **Scope:**
  1. `Workspace.subfolder(name)`: refuses a subfolder that is a symbolic link or does not resolve inside the workspace.
  2. One helper on the service base (`workspace_for_write(sub)`) used by renders, previews, the analysis cache, QC reports, credits, profiles, effects and imports, replacing the seven hand-written sequences.
  3. QC report names are unique (never replaced).
  4. `_earlier_effects` reads keys through `space.file()`.
  5. `UnicodeDecodeError`/`OSError` mapped to `BAD_WORKSPACE`/`BAD_PROFILE`; list operations report a broken item instead of failing.
- **Tests:** a symbolic link at `Trackwright/` and at each subfolder is refused by every writing tool (renders, previews, analysis, reports); an absolute or `..` key in `state.json`; a non-UTF-8 profile; a corrupt provenance in `render list`.
- **Effort:** S–M.

### TW-1708 Renders: never overwritten, never orphaned

- **Status:** done (2026-12-15). `renders.publish()` gives a finished temporary file its name with a hard link, taking the next `-N` name when it is taken (the result reports the name used); a provenance is created exclusively; a failure after the WAV removes it. Temporary files stay in the destination folder (tested with a spy on `mkstemp`). `problems()` returns `Problem(code, message)` (`RENDER_MISSING`, `NAME_MISMATCH`, `RENDER_CHANGED`, `SOURCE_GONE`, `SOURCE_CHANGED`) and the import guard refuses by code (`details.codes`). Tests in `tests/unit/test_render_files_tw1708.py`; each fix was checked by reverting it (the tests fail)
- **Priority:** 2
- **Findings:** D-06, D-18, T-02, T-16.
- **Scope:**
  1. Publish renders, previews and provenance with `os.link` (or exclusive creation), taking the next number on a collision; never `replace` over an existing file.
  2. A failure between the WAV and its provenance leaves neither.
  3. Temporary files are created in the destination folder (the surviving mutant `dir=None`).
  4. `renders.problems()` returns structured codes (`RENDER_CHANGED`, `NAME_MISMATCH`, `SOURCE_GONE`, `SOURCE_CHANGED`); the import guard uses the codes, not words in the messages.
- **Tests:** a pre-existing target is kept; two renders with the same name; a failure in each writer; a renamed render is refused; a missing source whose name contains "names" only gives a note; the temporary file is in the destination folder; the uncovered `mix_range`/`range_level_db` paths.
- **Effort:** S.

### TW-1709 Concurrent updates of workspace files

- **Status:** done (2026-12-15). `workspace.file_lock()` (a thread lock per file plus `flock`, never through a link) and `Workspace.locked()` (`Trackwright/.lock`) wrap the read-modify-write of `state.json` in `cubase_workspace` record/forget and in `record_import`; the analysis cache re-reads `hashes.json` under `analysis/.hashes.lock` before adding to it. Tests in `tests/unit/test_workspace_lock_tw1709.py` (30 threads, three processes, 30 concurrent hashes); without the locks three of them fail in each of three runs
- **Priority:** 2
- **Findings:** D-07.
- **Scope:** a per-workspace lock (a thread lock plus `fcntl.flock` on `Trackwright/.lock`) around every read-modify-write of `state.json` (`_own`, `record`, `forget`, `record_import`) and of the cache's `hashes.json`.
- **Tests:** the review's probe p4: 30 concurrent `record` calls keep 30 items; the same across two processes.
- **Effort:** S.

### TW-1710 Licences and credits that hold

- **Status:** done in code (2026-12-15); the read-only `cubase_library check` on the user's library is pending (it needs the user's folder). Sidecars strip text before validating and refuse blank titles and placeholder licences; a source or URL is **not** required (decision: own recordings have neither). `clip` and `bed` renders of a library file store a `LicenceRecord` (with the sidecar's SHA-256) in the provenance, and refuse `NO_LICENCE` without a valid sidecar unless `licence_confirmed` is given (recorded as the user's confirmation). Credits take the provenance's licence and are keyed by the source file (without a provenance, by the whole licence). The scan skips hidden folders, offers a link only when it and its sidecar resolve inside the library, and caches durations by path, size and mtime. Tests in `tests/unit/test_licences_tw1710.py`
- **Priority:** 2
- **Findings:** D-04, D-08, D-09, D-22.
- **Scope:**
  1. Sidecars: strip before validating; refuse empty and placeholder licences (`n/a`, `na`, `none`, `unknown`, `?`, …) and blank titles; decide whether a source or URL is required.
  2. `clip` and `bed` renders whose source is in a library folder read its sidecar, refuse a missing or invalid one (an explicit override is recorded), and store licence, attribution, source and the sidecar's SHA-256 in the provenance.
  3. Credits come from the provenance and are keyed by the source file, not the title.
  4. Library scan: skip hidden folders; symbolic links must resolve inside the library root; cache the scan by folder times.
- **Tests:** `license="   "`, `" N/A "`, `title=" "` refused and listed by `check`; two sounds with the same title keep both credits; a render from an unlicensed library file is refused; a link pointing out of the library is not offered.
- **Verification:** `cubase_library check` on the user's library folder (read-only) shows the same results as before for valid sidecars.
- **Effort:** M.

### TW-1711 Final QC tells only what it checked

- **Status:** done (2026-12-15). `verdict: "no_checks"` and `checked`; decision on the report: `cubase_final_qc` keeps no dry run (it never changes the project and a report never replaces one, TW-1707) but is no longer annotated read-only (`REPORT` annotations); the analysis tools' descriptions say they store results in the workspace cache. Delivery profiles gain `channel_bitrates_kbps` (Apple: mono 64–128, stereo 128–256, covered by Apple's page) and refuse a minimum above a maximum; the codec comes from the file's content when soundfile reads it, with an `extension` check that fails on a mismatch; `expected` states the ±2 % tolerance. The missing `delivery_plan` refusals (no output channel, fader at −∞) are tested. Tests in `tests/unit/test_final_qc_tw1711.py`
- **Priority:** 2
- **Findings:** D-05, D-12, D-13, T-05.
- **Scope:**
  1. `verdict: "no_checks"` (and a `checked` count) when no objective check passed or failed.
  2. The report becomes a write: its own action with a dry run, or the tool annotated as a write (decision recorded here); the analysis tools' descriptions say they write the cache.
  3. Bit-rate limits per channel count in `delivery.toml` (Apple: 64 kbps mono, 128 stereo, with the source); the codec from the file's format, flagging an extension mismatch; the tolerance stated in `expected`.
  4. Tests for every QC and delivery-plan branch listed in T-05.
- **Tests:** no targets → `no_checks`; a 96 kbps stereo MP3 fails Apple's minimum; a WAV renamed `.mp3` is flagged; bit-rate boundaries at ±2 %; each `delivery_plan` refusal.
- **Effort:** M.

### TW-1712 Profiles and protected ranges enforced by the server

- **Status:** done (2026-12-15). `cubase_edit_range` and the `gain`, `level` and `clip` renders refuse with `PROTECTED_RANGE` (already in the dry run) unless `allow_protected`, which is noted in the result. Ducking notes when the episode profile cannot be read. Point 3 took the non-breaking route: `start` keeps its default, and the level object now carries `voice_sha256` and `voice_start`, so another file or another start is refused with `LEVEL_MISMATCH` (objects from before have neither and are not checked). Profiles: the episode's show name is validated, sample rates must be positive, a minimum bit rate above its maximum is refused (TW-1711), replacing a built-in delivery profile is noted, and `expected_before_sha256` (from the dry run's `before_sha256`) refuses with `CHANGED`. Tests in `tests/unit/test_protected_tw1712.py`, including the review's probe p3
- **Priority:** 2
- **Findings:** D-11, D-14, D-15.
- **Scope:**
  1. `cubase_edit_range` and the `level`, `gain` and `clip` renders refuse with `PROTECTED_RANGE` when the affected span overlaps a protected range of the episode profile, unless an explicit override is given (recorded in the result).
  2. Ducking with `use_protected` raises or adds a note when the episode profile cannot be read.
  3. The level object carries the voice file's SHA-256 and start; `render` refuses a mismatch; `start` becomes required for `level` and `duck` (breaking: ask the user first, or keep the default and refuse when the file's start is known to differ).
  4. Profiles: the show name validated in `EpisodeProfile`; a note when a show replaces a built-in delivery profile; positive sample rates and min ≤ max bit rates; an `expected_before_sha256` argument that refuses with `CHANGED` when the file changed after the dry run.
- **Tests:** one per point, including the review's probe p3.
- **Effort:** M.

### TW-1713 Analysis cache that follows the algorithms

- **Status:** done (2026-12-15). `ANALYSIS_VERSIONS` (silences, speech, loudness, music) enters every cache key, so results of an older version are never served; silence and speech keys are `asdict()` of their criteria; size and `mtime_ns` are checked again after computing and nothing is stored if the file changed (`cache: "off"`). `tests/unit/analysis_versions.json` records each kind's version and the hash of the modules it depends on (`ANALYSIS_SOURCES`); `test_cache_versions_tw1713.py` fails when they change without a bump (checked by touching `reader.py`). The development guide explains the procedure. The first run after this change recomputes every cached analysis once (the keys changed)
- **Priority:** 2
- **Findings:** D-10, T-03, A-17.
- **Scope:**
  1. A version per analysis kind in the cache key, bumped whenever results change; entries from older versions are ignored.
  2. Keys built from the criteria objects (`dataclasses.asdict`), not by hand.
  3. Size and `mtime_ns` checked again after computing; nothing stored if the file changed.
  4. A test that fails when a module under `analysis/` changes without a version bump (for example a hash of the module's source recorded next to its version).
- **Tests:** each silence and speech criterion changed alone misses the cache; the same call again hits; an older version misses; a file rewritten during the analysis is not stored.
- **Effort:** S.

## Phase 3 — Audio analysis correctness

### TW-1714 Music beds keep the beat

- **Status:** done in code (2026-12-15); the check by ear of a bed rendered from the user's music in Cubase is pending. `render_bed` places every piece whole and crossfades over the start of the next one, the fading-out part being the music that followed the previous piece in the file (A-01); where the file has less left, that fades out early, with a note. Seam times and the length no longer subtract the fade. `curve`: `equal_gain` by default (identical passages sum to the original), `equal_power` as a choice. `plan_bed` refuses a loop not longer than its crossfade and an ending shorter than it (`parse_bed` too, also after `align`: A-02), and computes the repeats directly. Decision: no limit against the intro, since the fade now lies after each seam, inside the next piece. The output is preallocated (A-08). Music longer than the target is cut there with a fade out of up to 2 s (`fade_out`, A-11). The `music` cache version is now 2 (its module changed; its results did not). Tests: `tests/unit/test_bed_tw1714.py` (a click grid at 0.1 and 0.25 s fades, no bump on an aligned loop and +2 dB with equal power, the refusals, a cut target, no music after the loop, 10 against 40 minutes); old expectations in `test_music_tw1617` and `test_music_bed_tw1618` updated to the new seams.
- **Priority:** 3
- **Findings:** A-01, A-02, A-08, A-11.
- **Scope:**
  1. The crossfade blends the audio after `loop.end` (fading out) with the audio after `loop.start` (fading in), reading past the loop end, with a fallback when no audio is left; the length and the seam times no longer subtract the fade.
  2. An equal-gain curve for aligned loops (or a choice), so an aligned seam has no level bump.
  3. `plan_bed` and `BedSpec` refuse a loop not longer than its crossfade (and a fade longer than the intro); repeats computed directly.
  4. The output preallocated and written in place.
  5. A bed longer than its target is trimmed with a fade, or the result says so clearly; the `BedSpec` description matches.
- **Tests:** a click grid stays on the grid across seams for fades of 0.1 and 0.25 s; no level bump on an aligned loop; `loop.seconds <= fade` refused; a 40-minute bed in linear time; a target shorter than the file.
- **Verification:** a bed rendered on the test project from the user's music, checked by ear at the seams (recorded in the verification log).
- **Effort:** M.

### TW-1715 One frame reader for every analysis

- **Status:** done (2026-12-15). `analysis/frames.py`: `iter_blocks` (every block checked: soundfile errors and a NaN or infinite sample are `BAD_AUDIO`, the latter with `details.seconds` of the first one), `Frames` (exact `size / rate` times), `Framer` and `iter_frames` (a `prepare` step per block, so filter states carry over). `AudioInfo` and `probe` moved there from `reader.py`. `analysis/dsp.py`: amplitude and power dB, LUFS, `k_weighting` and a stateful `KWeighting`. Speech, leveling (`k_power_bins` now returns its exact bins per second), voice diagnostics (bins carry their exact length to every finding), loudness (`Loudness.step_seconds`, used by the QC's level changes and loudest moment) and `reader.measure` all read through it. Voice diagnostics skip the bands above Nyquist and report those findings with `measurable: "no"` (sibilance at 8 kHz, clicks too at 6 kHz). Decision on channel weights: the 5.1 weights for six channels and the 5.0 weights for five (L R C Ls Rs, the order of EBU Tech 3341 case 6, now a test at −23.0 LUFS); every other layout weighs each channel 1.0 (a file carries no channel map to go by). Texts corrected (digital silence is under −120 dBFS, the short-term −inf, leveling's "values per second"); `sibilance_finding` has no hidden `rate=48000`. Results at 44.1 and 48 kHz are unchanged (the existing tests pass as they were); the cache versions are bumped anyway (silences and speech 2, loudness 3, music 3), and `frames.py` and `dsp.py` join their sources. Not in scope and left as they are: the three tables of audio suffixes (A-12). Tests: `tests/unit/test_frames_tw1715.py` (an event at 589 s of a 10-minute file at 22.05 and 11.025 kHz found within 50 ms by speech, leveling, voice and short-term loudness; NaN, +inf and −inf refused with their time by five analyses; non-audio files; voice diagnostics at 8 and 6 kHz; loudness with 1, 3 to 7 channels and the surround case of Tech 3341; frames and framer).
- **Priority:** 3
- **Findings:** A-03, A-06, A-09, A-10, A-12, A-13.
- **Scope:**
  1. `iter_frames(path, frame_seconds)`: exact frame times (`frame / rate`), a finiteness check that refuses with `BAD_AUDIO` and the time of the first bad sample, and soundfile errors mapped to `BAD_AUDIO`.
  2. Speech, leveling, voice diagnostics, loudness and `reader.measure` moved onto it; one `dsp.py` for amplitude and power dB, LUFS and K-weighting.
  3. Voice diagnostics skip bands above Nyquist (reported as not measurable).
  4. 5.1 channel weights only for six channels; other layouts weighted 1.0 or refused (decision recorded here).
  5. Docstrings corrected; the hidden `rate=48000` default removed.
- **Tests:** an event late in a file at 22.05 and 11.025 kHz is found at its time (speech, leveling, voice, short-term loudness); a NaN and an `inf` sample give `BAD_AUDIO` with their time; voice diagnostics at 8 kHz; loudness with 3, 4, 5 and 6 channels. Existing results at 44.1 and 48 kHz unchanged (bump the cache versions of TW-1713 anyway).
- **Effort:** M.

### TW-1716 True peak across block edges

- **Status:** done (2026-12-15). `loudness.TruePeak`: each block is oversampled with the previous block's last 64 samples in front; only the values of samples with 32 samples of context on both sides are counted, the rest waits for the next block, and the end of the file is counted with zeros after it, as when the whole file is oversampled at once. Before, the values near each 10 s edge were computed with zeros after the block: a DC offset of 0.9 read +0.17 dBTP instead of −0.91. The loudness cache version is now 4. Tests: `tests/unit/test_true_peak_tw1716.py`: DC, 20 Hz and DC plus 30 Hz across three block edges equal a whole-file oversampling within 0.01 dB at 44.1 and 48 kHz (they fail with no margin, and with a margin of 4); sines with peaks between samples up to a quarter of the rate within the Tech 3341 tolerance for true peak (+0.2/−0.4 dB); a five-sample file and one ending seven samples into a block; the sequence of Tech 3341 case 5 at both rates (−23.0 LUFS). The EBU's own true-peak test files are not in the repository: the true-peak cases here are analytic signals, not those files.
- **Priority:** 3
- **Findings:** A-04.
- **Scope:** keep the last input samples of each block for the next one and report only the oversampled outputs whose filter support is complete; handle the end of the file separately.
- **Tests:** low-frequency and DC-offset signals across a 10 s edge equal a whole-file oversampling; the EBU Tech 3341 true-peak cases and more loudness conformance sequences at 44.1 and 48 kHz.
- **Effort:** S.

### TW-1717 Music analysis within a memory budget

- **Status:** done (2026-12-15). `frames.read_mono` reads the file in checked blocks into one preallocated float32 channel; `music.features` computes the spectrogram 2048 frames (about 20 s) at a time and keeps only the onset flux, the band and chroma features, once for the tempo and the loops (and for `seam_score` in a bed); `find_ending` squares the audio a minute at a time. `refine_end` computes the envelope only around the spans it compares (1 s of context; equal to the whole-file envelope within 0.1 %), and `find_loops` drops duplicate candidates before refining, so it refines only the loops it returns. Measured with `tracemalloc` on the 120 BPM pattern repeated, 16-bit stereo at 48 kHz: 10 minutes went from 1.86 GB and 5.1 s to 207 MB and 0.8 s; 20 minutes take 380 MB and 1.6 s, with the same tempo and loops. The results on the four synthetic songs of TW-1617 are identical to before; the music cache version is now 4 (float32 can move a loop end by a sample or two). No lower length limit was needed. Tests: `tests/unit/test_music_memory_tw1717.py` (20 minutes of stereo through the tool under the channel's size plus 200 MB; float32 mono gives the same tempo, ending and loops; features in chunks of 37 frames equal the whole spectrogram; the local envelope equals the whole file's; one refinement per loop returned).
- **Priority:** 3
- **Findings:** A-07, A-14.
- **Scope:** read in float32 and compute the spectrogram and its features in chunks (or set a lower length limit for the music tools, documented); compute the envelope once in `refine_end` and deduplicate candidates before refining.
- **Tests:** a memory guard (peak under a few hundred MB for 20 minutes of stereo), the same loops and tempo as before on the existing cases.
- **Effort:** M.

## Phase 4 — Tests and mutation testing

### TW-1718 Test-suite quality

- **Status:** done (2026-12-15).
  1. `test_analysis.py`: runs of quiet and loud windows with a fixed threshold; every silence lies inside one quiet run and reads as quiet, every quiet run at least `min_seconds` long (with something left after padding) is found where expected, and a longer minimum never adds silences. Four mutants of `find_silences` (the last run dropped, no padding at the end, double the minimum, a looser threshold) each fail them.
  2. 69 bare `pytest.raises` on coded errors now assert the code, which was recorded by running the suite (a throwaway pytest plugin), not guessed; the three loops whose cases end in different codes assert one per case.
  3. `parse_seconds`: after the first field, minutes and seconds below 60; ASCII digits only (`"1:75"`, `"0:99:99"`, `"٣"` are not times; `"90"` and `"75:00"` still are). `tests/unit/test_timefmt.py`, with a format/parse round trip to the millisecond up to 100 h. Manual updated.
  4. The three tautologies: the folders `create()` made, the start time by pattern and parse, and a minimum beat count before the `all()`.
  5. 60 Hz hum and four clicks in 40 s (`moderate`) in `test_voice_diagnostics_tw1623.py`; a music file with no beat, loop or ending in `test_music_tw1617.py`. That test found the "no ending" note wrong: `find_ending` returns nothing only for a file under 1 s or never above −60 dBFS (music that never falls gets an ending at its last moment), so the note now says that; the music cache version is 5 (the note is part of the cached result). It also found that **a steady drone (a held chord) gets a confident tempo** (0.86, 11 beats on 5 s): its spectral flux is small (peaks of 15 against hundreds for real attacks) but periodic. Not changed here, since the tempo detector was tuned by ear; a level-independent onset threshold needs its own issue and listening.
  6. The four test files that rely on simulator-only behaviour say so in their docstring, with the dated entry of `docs/verification.md` where Cubase was observed.
  7. Properties: profile precedence (the highest layer that sets a value wins, with its origin) and the `profile_toml` round trip (`test_profiles.py`); `Workspace.file` never resolves outside the workspace, with a symbolic link that leads out (`test_workspace.py`); render names safe, stable and never an existing render or provenance (`test_renders.py`); `merge_moments` ordered, at least `within` apart, every reason kept once (`test_qc.py`); `credits_of` one credit per source file or whole licence with every skill (`test_workspace.py`); `cache_key` different for any different kind, hash or parameter, including 1 against 1.0 and True (`test_cache.py`). New files are named by module (T-14).
- **Priority:** 4
- **Findings:** T-06, T-07, T-08, T-09, T-10, T-11.
- **Scope:**
  1. The silence-detection property on generated runs of quiet and loud windows, with soundness and completeness checks.
  2. `.code` asserted for every `PreconditionFailedError`/`PolicyError`, and `match=` inside loops.
  3. `parse_seconds`: minutes and seconds below 60, ASCII digits only; a property test of the format/parse round trip (a code change: destructive edits take these times).
  4. Tautological assertions replaced with literal values and minimum counts.
  5. 60 Hz hum, the `moderate` click grade, music without beat, loop or ending.
  6. Tests that rely on simulator-only behaviour say so in their docstring and link the verification log.
  7. Property tests where the review found them worth it: profile precedence and `profile_toml` round trip, `Workspace.file` containment, render names, `merge_moments`, `credits_of`, cache-key injectivity.
- **Effort:** M.

### TW-1719 Simulator and script conformance for writes

- **Status:** done (2026-12-15). `tests/script/test_conformance.py` compares 17 more operations (`ping`, `events`, `da.convert` both ways, `da.param.setDisplay`, `pm.collections`, `pm.entries` with and without a filter, `pm.set` into an empty insert slot, `sel.step` both ways, `transport.setTime`, `transport.setTempo`, `auto.control` with and without touch, `cmd.run`) and 13 more error cases (a display value that is not text, on a missing object, with a wrong `expectTitle`; an empty uid; a plug-in into a taken slot; a bad direction, `which`, display or empty time; a tempo out of range; an unknown automation control, a value out of range, an unknown command). Writing them, reading the script and the simulator side by side found two differences, both fixed in the simulator and now held by these cases: `da.param.setDisplay` did not check `expectTitle` and checked the object before the value (the script refuses a non-text value first). One case is left out on purpose: `pm.entries` with a collection out of range depends on what Cubase's API returns, which the Node harness does not model and nobody has observed. F-03: the simulator's write guard reports the base of the scope, the mixer for `scope="mixer"`, as the script does (a conformance test compares both). F-04: `Param.edit_lock`; with it, the service's own `PARAM_LOCKED` refusal and the script's `PRECONDITION_FAILED` for `da.param.set` and `da.param.setDisplay` are tested (`test_service_writing.py`); no edit-locked parameter has been seen in Cubase. `docs/development.md` updated.
- **Priority:** 4
- **Findings:** F-01, F-03, F-04.
- **Scope:** conformance cases for `da.param.setDisplay`, the preset ops, `sel.step`, `transport.setTime/setTempo`, `cmd.run`, `auto.control`, `da.convert`, `events` and `ping`; the simulator's `base` for `scope="mixer"`; a `Param.edit_lock` field so the edit-lock refusal can be tested.
- **Effort:** S.

### TW-1720 Mutation testing for the new modules, in CI

- **Status:** done, with floors as a ratchet (2026-12-15; the user chose the ratchet over reaching 85/75 now).
  1. `[tool.mutmut]` covers the 27 modules of the plan, in its order; the whole unit suite is selected, since mutmut runs only the tests that reach each mutated function (so a module tested from another file is reached). Needed for that: `also_copy` with the files the documentation and plugin tests read, the real CoreMIDI test deselected (creating system MIDI ports fails in mutmut's workers, `OSStatus -2`), and the analysis-version guard of TW-1713 skipping itself inside `mutants/`, where the sources it hashes are rewritten.
  2. First full run: about 11,000 mutants, 28 min on 8 workers; 2,388 survived. A script classified them by their diff: 368 only change an error or note text (`[message]`, left out of the rate), 567 only another string (`[string]`, often equivalent), 1,453 change logic (`[unreviewed]`). They are in `tests/mutation_baseline.txt` with that category; they were not reviewed one by one. Rates without the message mutants: from 69 % (`core/qc`, `core/writing`) to 98 % (`core/timefmt`); about 6 of the 27 modules reach the review's 85/75 %. Killed now: the pilot's `State.find` (`and` → `or`; the pilot's temporary-folder survivor in `render_file` was already killed by TW-1708), and the policy messages, which a group run showed survived or not depending on which tests mutmut picked (`test_mutation_edges.py` asserts all seven; `core/policy` went from 81 % to 96 %, and its floor with it).
  3. `scripts/mutation.py` (`run`, `run --group`, `run --changed BASE`, `check`, `baseline`) and `.github/workflows/mutation.yml`: nightly and on demand, five groups in parallel (`ipc`, `files`, `core-edits`, `core-tools`, `analysis`) with a 60-min cap each; on pull requests, only the changed modules. The job fails on a survivor not in the baseline or a module under its floor in `tests/mutation_thresholds.toml`: each module's rate in the first run, rounded down; `baseline` only ever raises a floor. The `ipc` group was run end to end locally (3 min on 8 workers); the workflow itself has not run on GitHub yet.
  4. `make mutation` runs the whole set through the same script. `tests/unit/test_mutation_config.py` keeps the groups, the workflow matrix, the floors and the baseline categories consistent. `docs/development.md` rewritten.
  - **Follow-up:** raising the floors toward 85/75, module by module, starting with `core/qc`, `core/writing` and `core/base`, needs its own issues.
- **Priority:** 4
- **Findings:** R-02 and the review's mutation plan.
- **Scope:**
  1. `[tool.mutmut]` extended in the order of the plan (importing, analyzing and cache, timefmt, ranges, writing, base, exporting, rendering, QC and delivery, then ducking, speech and loudness), each with its own test selection, including the files that test it indirectly.
  2. Kill the meaningful survivors of the pilot (temporary-file folder, `State.find`, messages asserted with `match=`); equivalent mutants on tuned constants marked `# pragma: no mutate`.
  3. A separate CI workflow, nightly and on demand, with a time cap; on pull requests only the changed modules; a checked-in baseline of reviewed survivors; the job fails on a new survivor or a kill rate below the thresholds agreed after the first full run (proposal: 85 % safety modules, 75 % analysis modules, leaving out message-only mutants).
  4. `make mutation` runs the same set locally.
- **Acceptance:** the kill rate on every module in the set is at or above its threshold, and the baseline is reviewed.
- **Effort:** M.

### TW-1721 Test infrastructure

- **Status:** done (2026-12-15). T-12: the real CoreMIDI test carries the `coremidi` marker and runs only with `TRACKWRIGHT_COREMIDI=1`, which CI sets (not keyed on `CI`, which the mutation workflow also has, and port creation fails in mutmut's workers); its fixed 0.2 s wait for the connection is now a probe sent until the peer hears it (late probes are left out of the comparison). T-15: `HostClient` takes `clock`, `wait` and `acquire` (the real ones by default); `tests.support.VirtualClock` passes time only when the client would wait, so the eight deadline tests of `test_mutation_host.py` assert the exact waits (0.4 s in all, never the 5 s default) without waiting; with the remaining time replaced by the default in `call`, two fail. One real-time timeout test stays in `test_host.py`, so the defaults are exercised. `test_mutation_host.py` went from about 3 s of real waits to 0.6 s in all. Local coverage is 97.6 % instead of 98.3 % because the CoreMIDI test is skipped there. T-13: `tests.support.Launcher` and `make_service`, a `project` fixture in `tests/unit/conftest.py`, and `tests/audio.py` (noise, tone, sine, stereo, write); 14 identical `Launcher` classes, 9 identical `project` fixtures and 5 service factories replaced, and `test_analysis.py` and `test_loudness.py` use `tests/audio.py`; the other files' signal helpers differ in levels and signatures and stay until those files are touched. T-14: new test files named by module or tool, documented in `docs/development.md` with the shared helpers and the CoreMIDI row of the test table.
- **Priority:** 4
- **Findings:** T-12, T-13, T-14, T-15.
- **Scope:** the CoreMIDI port test behind a `coremidi` marker (on in CI) that polls instead of sleeping; `tests/audio.py` with the shared synthetic signals and `conftest` fixtures (`project`, `launcher`, `make_service`); new test files named by module or tool; an injectable clock in the host client's deadlines so tests do not wait for real timeouts.
- **Effort:** M.

## Phase 5 — Maintainability and infrastructure

### TW-1722 Small infrastructure fixes

- **Status:** done (2026-12-15); script **1.6.3**, not yet installed in Cubase. (1) The socket folder comes from the macOS per-user temporary folder (`confstr`), the same with `$TMPDIR`, with another `$TMPDIR` and without it (checked here: `env -i` gives the same `/var/folders/…/T/`); elsewhere `$TMPDIR` as before; the tests still follow `$TMPDIR`, so none reaches the real bridge's folder. (2) `events` with `since` reads by sequence and removes nothing: the script keeps its last 500, answers at most 120 a time with `more`, counts the ones that fell out as `dropped`, and restarts the count after a reload; each server keeps its own place, keyed by script session; without `since` the script hands everything over and empties the buffer, as before, and an older script ignores `since`. The pages are new: 500 events (about 80 bytes each) never fitted in one 15 KB answer, so the old call failed with `RESPONSE_TOO_LARGE` after emptying the buffer. (3) `prepare_socket_dir` refuses a symbolic link before `mkdir`, and a file in the way, with `BRIDGE_UNAVAILABLE` (a dangling link raised `FileExistsError`). (4) The installer removes its `.tw-*.js` when writing, `chmod` or `replace` fails. (5) A project folder is guessed only with a `.cpr` beside its `Audio/` (file names only); a library folder called `Audio` no longer counts. (6) `cubase_remove_selected_track`'s dry run says in `instructions` that a selected folder or marker track cannot be seen and would be removed too, and asks for the user's confirmation; the tool description says so, and the manual no longer suggests `cubase_run_command` for those tracks (it refuses that command). (7) `core/timing.Timing` holds the service's waits (settle, controls, recording start, stall and beat limit, save); the layers below `core` keep their named limits, listed in its docstring; `cli.make_service` returns `CubaseService`. Not done: a `[timing]` configuration section (optional in the finding).
- **Priority:** 5
- **Findings:** I-07, I-09, I-10, I-12, I-14, I-15, X-04.
- **Scope:**
  1. The socket folder from the per-user temporary folder of macOS, the same with or without `$TMPDIR`.
  2. `events` read by sequence from a ring buffer in the script (goes with the next script version).
  3. `prepare_socket_dir`: `lstat` before `mkdir`.
  4. The installer removes its temporary file on failure.
  5. The project-folder guess requires a sibling `.cpr` or leaves out the library folders.
  6. `remove_selected_track`: the limit documented, or a confirmation in the dry run.
  7. One `Timing` dataclass for every timeout and wait; `make_service` typed.
- **Effort:** S–M.

### TW-1723 Structure

- **Status:** done in part (2026-12-15; complexity corrected by TW-1724); no behaviour change except the corrected texts below. (1) `core/session.CubaseSession` holds the host, the operation lock (TW-1703), the session pin and `Cleanup`/`restoring` (TW-1704); `ServiceBase` keeps `call`, `host`, `pinned_session`… as pass-throughs, so tools and tests keep their names. The verified selection, cursor and locator steps of TW-1702 stay in `base` and `project`. (2) **Not done:** tools as classes and a project-files port for the podcast tools; `CubaseService` still has its mixins. (3) `server.py` keeps the instructions and `build_server`; the 49 tools are in `tools/` (`reading`, `writing`, `project`, `podcast_checks`, `podcast_plans`, each with a `register()`), with `TrackArg`, `DryRunArg`… and the annotations in `tools/common.py`. `core/models/` has one module per group and exports every name as before; `ProjectSpan` is the base of speech regions, silences and duck spans. All 83 models' JSON schemas were compared before and after: identical. (4) `atomic_write` and `file_lock` moved to `fileio.py`, so `analysis/cache.py` no longer imports `workspace`; `core/{ducking,leveling,music,qc}` are now `duck_planning`, `level_planning`, `music_analyzing` and `final_checking`. (5) Split: `_resolve_profile`, `hum_finding` (its thresholds named, citing TW-1623's calibration), `find_loops`, `plan_spans`, `level_voice` and the simulator's `_apply_transport_move`; `voice.py` became `voice.py` (reading) and `voice_findings.py`, `music.py` gave the bed to `bed.py` (the music cache version went to 6, results unchanged), `rendering.py` gave the previews to `previewing.py` and the bed and clip requests to `render_specs.py`. (6) Removed: `PROTECTED_TAG_TOOLS`, `Transport.TIME_BARS`, `WritePolicy.describe()` (tests only), `music.nearest_zero` and `ZERO_SEARCH`, `installer.STEPS`, `profiles.Layer`. `nearest_zero` was never called, so the loop start's description, "moved to a zero crossing", was wrong: it now says what it is. D-21: `existing_workspace()` for reading joins `workspace_for_write()`. Acceptance: no module over 500 lines (the largest is 461). Complexity is **not met** by the review's measure: ruff's McCabe finds nothing over 20, but radon (`make static`, TW-1724) still rates seven functions D: `WorkspaceMixin._own` (22), `ImportMixin._confirm_import` (26), `RenderingMixin.render` (27), `PreviewMixin.preview` (21), `CommandingMixin.split_at_locators` (21), `QualityMixin.final_qc` (23) and `voice._read` (26); they remain to split; the whole suite passes unchanged apart from imports. Mutation testing: `fileio`, `session`, `previewing` and `render_specs` joined the scope (31 modules), starting at the rate their code had (64, 73, 64 and 58 %); a full run plus reruns, with new tests killing what the moves and TW-1721 had left: `policy` 98 %, `host` 87.4 %, `detect` 91 %, `leveling` 86.1 % (`_segment_gain` tested case by case), `importing` 80.6 %; no floor lowered.
- **Priority:** 5
- **Findings:** X-01, X-02, X-03, D-21, A-16, F-05, D-20.
- **Scope:** gradual moves towards the structure proposed in the review, keeping `CubaseService` as a façade so tool names and tests do not change:
  1. `CubaseSession` with the verified primitives of TW-1702, the lock of TW-1703 and the cleanup of TW-1704.
  2. Cubase tools as classes composed with a session; podcast tools depending on `analysis/` and a project-files port.
  3. `server.py` split into `register_*` modules per group with shared `Annotated` aliases; `models.py` split per group with a shared time-span base.
  4. `analysis/cache.py` no longer imports `workspace`; the `core/` and `analysis/` name pairs renamed.
  5. `_resolve_profile`, `hum_finding`, `find_loops`, `plan_spans`, `level_voice` and `_apply_transport_move` split; named thresholds with their sources.
  6. Dead code removed or used.
- **Acceptance:** no behaviour change (the contract test of TW-1701 and the whole suite pass unchanged); no module over 500 lines; no function over C complexity outside the simulator.
- **Effort:** L.

### TW-1724 Repository hygiene

- **Status:** done except the release (2026-12-15). The CHANGELOG's Unreleased covers TW-1606 to TW-1624 and TW-1701 to TW-1724 in both languages, with 49 tools, script 1.6.3 and the upgrade steps (TW-1635 is in progress, so its two fixes are told under TW-1616). `except RuntimeError:` in the four places that named `soundfile.LibsndfileError` beside it (a subclass, checked; `analysis/qc.py` had gained a fourth); since `reader.py` is part of every cached analysis, the four cache versions went up (results unchanged). `make static` runs radon and vulture with `uv run --python 3.14 --with` (not a gate): vulture finds nothing at 80 % confidence; radon lists seven functions of rank D, which corrects TW-1723's status. numpy 2.5.5, pydantic 2.14.4 (pydantic-core 2.50.5) and ruff 0.17.7 are patch updates; hypothesis 6.174.1 is a minor one; the whole suite passes on them. The release's full mutation run found 24 survivors the earlier runs had counted as killed (false kills, see below: the same mutants survive against TW-1723's code, and one test depended on the clock); new tests (`test_mutation_release.py` and four extended ones) kill 16, the other 8 only change text or are equivalent and are recorded as such; no floor lowered. **The nightly job then failed from 2026-12-16 to 2026-12-20**, for two reasons. (1) False kills in the local baseline: mutmut's parallel workers clean the same pytest temporary folder, the loser of the race gets a `PytestWarning` and `filterwarnings = error` failed whichever test was running (reproduced: 2 of 235 runs of a known survivor); only that warning is now ignored. (2) Tests that depended on the machine: the linear-time test of the music bed (now measured in memory, not seconds), a request timeout and the report names (real clock), and `delivery.toml` (a case-insensitive disk on the runner). New tests for the survivors that change behavior; the others are recorded with their reason. At the user's request the workflow no longer runs every night: a push to `main` that changes code or tests starts it. **Not done:** the plugin's `.mcp.json` still pins `trackwright==0.5.0`; it changes with the release (TW-1634), which is the user's to publish.
- **Priority:** 5 (the CHANGELOG part goes with the next release)
- **Findings:** R-01, R-03, R-04.
- **Scope:** the CHANGELOG's "Unreleased" brought up to date (TW-1606 to TW-1624, 49 tools) in both languages; the plugin pin released with TW-1634; `except RuntimeError:` in the three redundant PEP 758 places; the static tools run with Python 3.14 in a `make` target; patch updates of numpy, pydantic, hypothesis and ruff.
- **Effort:** S.
