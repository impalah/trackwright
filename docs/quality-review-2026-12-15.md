# Code quality review (2026-12-15)

**English** · [Español](quality-review-2026-12-15.es.md)

Second review of Trackwright, at commit `1829018` (version 0.5.0 plus the unreleased E15/E16 work, script 1.6.1). It follows the [first review of 2026-11-14](quality-review.md), whose findings were fixed in epic E14. Since then about 9,800 lines were added to `src/`, mostly the podcast tools (workspace, renders, profiles, library, audio analysis). This review looks for hidden bugs, code smells, structural problems and gaps in the tests, and adds a mutation-testing pilot on the new modules. The remediation plan is epic [E17](issues/E17-quality-remediation-2.md).

Finding IDs refer to this document only. They do not continue the IDs of the first review.

## Method

- **Four independent read-only reviews**, each with its own scope and its own probes:
  - the audio analysis package (`analysis/`, `exports.py`), with synthetic signals only;
  - the new domain services (`core/` E15/E16 mixins) and the file modules (`workspace`, `renders`, `profiles`, `library`), with probes against the simulator in temporary folders;
  - infrastructure, the original core, the Cubase script, the simulator and the architecture, including a check that the E14 fixes still hold;
  - the test suite: coverage, weak assertions, missing cases, and a mutation-testing plan.
- **Tools,** run through `uv`/`uvx` with nothing installed in the project:
  - pytest with branch coverage, ruff, mypy strict;
  - radon (complexity and maintainability), vulture (dead code), pylint `duplicate-code`;
  - pip-audit, `uv tree --outdated`;
  - mutmut 3.8.1 on a clone of the repository (pilot on six new modules).
- **Safety:** nothing touched the user's Cubase, the running bridge or the MIDI ports. Probes ran against `FakeCubase`, the node harness of the real script, or private sockets, in temporary folders. No repository file was changed by the reviews.
- **Evidence:** every finding cites `file:line` and is marked **confirmed** (read in the code, reproduced or measured) or **suspected** (plausible, not reproduced). The coordinator ran the probes of every high-severity finding again before including it: D-01 to D-06, A-01, A-03, A-06, I-01 to I-04. Behaviour shown only against the simulator is marked as such; it still has to be confirmed in Cubase where the real timing matters.

## Summary

The transport and safety plumbing from E14 holds: session pinning, no automatic retry of writes, the hardened bridge, the write policy and the simulator conformance against the real script were all checked again. Static quality is good (strict mypy and ruff clean, average complexity A, 97.8 % branch coverage, no known vulnerabilities).

The weak points are elsewhere:

1. **Destructive edits can land on the wrong target and be reported as verified.** The primitives that drive Cubase's GUI state (select a track, move the cursor, set a locator) do not check that the change landed. Two tool calls can also run at the same time and mix their selections. Against the simulator, a single-track delete removed events from another track, outside `allowed_tracks`, and returned `verified: true`. A range delete removed 0–20 s instead of 10–20 s (I-01, I-02, I-03).
2. **The new file modules break their own promises.** Renders, previews and QC reports can be written outside the project through a symbolic link. Renders can overwrite an existing file. A sound with a blank licence is offered. `cubase_final_qc` says "pass" when nothing was checked. An early export `confirm` loses the solo restore and later reports a verified stem (D-01 to D-06).
3. **Several analysis results are wrong in specific cases.** Bed seams shift the beat by the crossfade length. A loop not longer than its crossfade hangs the server. Times drift by several seconds at 22.05 and 11.025 kHz. One NaN sample corrupts the loudness. The analysis cache survives changes to the algorithms (A-01 to A-06, D-10).
4. **The tests cover lines, not behaviour, in some places.** 17 MCP tool wrappers never run, so nothing checks that `dry_run` reaches the service. The mutation pilot on six new modules killed 77 % of the mutants that the tests reach, and the survivors include a temporary file that can be created outside its folder (T-01, mutation section).
5. **Structure:** `CubaseService` is made of 20 mixins that inherit from each other, `server.py` and `models.py` are 1,000-line monoliths, and the workspace lookup is written by hand seven times with different checks, which is how D-02 happened (X-01, X-02, D-21).

| Severity | Count | Examples |
|---|---|---|
| High | 13 | edit on the wrong track reported as verified; no lock between tool calls; writes outside the project through symbolic links; blank licence offered; QC "pass" without checks; solo restore lost; bed seams shift the beat; bed planning hangs; MCP wrappers never tested |
| Medium | 30 | renders overwritten; `state.json` loses concurrent updates; credits merged by title; stale cache; protected ranges not enforced by the server; time drift at 22.05 kHz; true peak too high at block edges; NaN corrupts analyses; music analysis memory |
| Low | 41 | dead code, error mapping, documentation of thresholds, small robustness gaps, test style |

## Metrics

| Metric | Value | Comment |
|---|---|---|
| Size | `src/` ≈ 16,000 lines of Python + 1,133 lines of ES5 script; tests ≈ 11,700 lines | `server.py` 1,010 and `core/models.py` 1,019 are the largest files |
| Tests | 887 passed, 18 skipped, ~30 s | integration tests are opt-in |
| Branch coverage | 97.81 % (`fail_under = 95`) | below 95 %: `server.py` 91 %, `core/qc.py` 91 %, `fake/writes.py` 90 %, `coremidi.py` 94 %, `renders.py` 94 % |
| Mutation score (pilot, 6 new modules) | 1,042 killed of 1,356 mutants reached by the selected tests (77 %); 287 more not reached | details in the mutation section |
| Cyclomatic complexity | average A (3.96) over 875 blocks | D: `analysis/voice.hum_finding` (28), `fake/editing._apply_transport_move` (22); C (13–20): `core/profiling._resolve_profile`, `music.find_loops`, `ducking.plan_spans`, `voice._read`, `leveling.level_voice`, `speech.detect_speech`, `detect.find_silences`, `voice.reverb_finding`, `base.resolve_track`, `music.estimate_tempo`, `loudness.measure_loudness` |
| Maintainability index | A everywhere except `core/models.py` (B, 13.0) | |
| Duplication (pylint) | 9.98/10 | partial: see the PEP 758 note |
| Dead code (vulture) | `analysis/music.nearest_zero`, `core/writing.PROTECTED_TAG_TOOLS`, `core/tags.TIME_BARS`, `core/policy.describe` (tests only), `installer.STEPS`, `profiles.Layer` | the rest are pydantic fields and tool functions (false positives) |
| Vulnerabilities (pip-audit) | none | |
| Outdated direct dependencies | numpy 2.5.4 → 2.5.5, pydantic 2.14.3 → 2.14.4, hypothesis 6.170.15 → 6.174.1, ruff 0.17.4 → 0.17.7 | |
| ruff / mypy strict | clean (161 files) | |

**Tool compatibility (PEP 758):** five places use the unparenthesised `except A, B:` form (`exports.py:47`, `library.py:75`, `analysis/reader.py:90`, `analysis/cache.py:67,91`). radon, vulture and pylint fail to parse them when they run on an interpreter older than 3.14, so those files were left out of some metrics. Parentheses cannot be added: `ruff format` removes them again. See R-03.

## What the first review fixed and still holds

Checked again in this review: the pinned session sent with writes and no implicit `hello` (first review I-02), the minimum time budget for writes (I-03), the bounded reassembly and line sizes, the private socket folder with ownership and mode checks, the socket deleted only by the bridge that created it, the write policy per command key, the routing guard in the script, the script version check, and the simulator checked against the real script under node. The 57 command keys match between the script and Python.

Not fully fixed: the Python fix of the first review's I-07 (stray frames) was never mirrored in the script (S-03 here); the dangling-symlink case of I-11 (I-10 here); and the temporary-file leak of the installer fix I-12 (I-12 here).

## Findings

Effort: S (hours), M (a day or two), L (more).

### 1. Writes to Cubase and GUI state

| ID | Sev | Finding | Location | Status | Fix | Effort |
|---|---|---|---|---|---|---|
| I-01 | high | `select_channel` never checks that the selection landed. When it lags, a single-track delete runs on the track selected before, ignores `allowed_tracks`, and reports `verified: true`, because the before/after probes also read the wrong track | `core/base.py:280-283`; used by `core/ranges.py:237-264`, `core/importing.py:88,133` | confirmed (simulator, selection made to land after the 1 s settle time) | raise `SELECTION_NOT_APPLIED` when `da.base` is not the requested channel after the wait; check it again right before every destructive command and before an import lands | S |
| I-02 | high | Cursor and locator moves are not checked before a destructive range edit. When a move lags, `edit_range("10","20","delete_time")` deleted 0–20 s on every track; the wrong locators are in the result but nothing compares them | `core/project.py:97-117`; `core/ranges.py:52-65,318-330` | confirmed (simulator) | raise `CURSOR_NOT_MOVED` / `LOCATOR_NOT_SET` when the target is missed; compare the locators with the expected bars before *Select in Loop* | S |
| I-03 | high | Nothing stops two tool calls from mixing their selection, cursor and locator steps. Tools run in threads (`anyio.to_thread`), and the bridge only serialises single writes. A `select_track` loop running during `edit_range(track="POC-TEST")` made the delete hit POC-INSTR in 3 of 3 runs, twice with `verified: true` | `server.py:121`, `core/base.py:93-95`, `host.py:131`; also `core/commanding.py:188-209` | confirmed (simulator) | a process-level lock taken by `@operation` for every tool that touches selection, cursor, locators, the edit tool or automation; across processes, a lock file in the socket folder or a lease in the bridge | M |
| I-04 | high | `record_automation` cleanup stops at the first failing step. If the touch release times out, playback keeps running with Write automation on, overwriting existing automation; if the first touch timed out but was executed, the release is never sent | `core/automation.py:384-411,433-440` | confirmed (simulator) | each cleanup step on its own, best effort, failures in notes; stop the transport first; always send `touch:false` once a touch was attempted; allow `transport.stop` under a stale session | S |
| S-01 | high | Queued idle requests in the script never expire. A write that Python already reported as "TIMEOUT, outcome unknown" can still run later, for example when the macOS file picker that blocked Cubase closes. If the model re-issued it after reading nothing, the edit runs twice | `Trackwright_Bridge.js:566`, `:989-1030` | suspected (the missing expiry is in the code; the late execution was not observed) | Python sends a `ttl_ms`; the script stamps the arrival time and answers `EXPIRED` (not executed) for older requests; Python maps it to `outcome: not_executed` | S |
| I-05 | medium | Errors raised in `finally` cleanup replace the original error, including a destructive command's "TIMEOUT, outcome unknown" | `core/ranges.py:258-262,340-343`, `core/writing.py:379`, `core/commanding.py:260` | suspected | a `_cleanup()` helper that collects `TrackwrightError` into `details.cleanup_errors` and always re-raises the original | S |
| I-06 | medium | The second phase of an export restores solo with a runtime id saved in the first phase. After a script reload, `cancel` wrote the solo tag to another object and left the track soloed | `core/exporting.py:189-212`, `core/base.py:127` | confirmed (simulator) | store the session with each solo change; re-resolve the channel by uid, or refuse with `STALE_SESSION` and list the solos to restore by hand | S |
| S-02 | medium | `auto.control` applies the touch before checking the value: a refused call leaves the control touched. Nothing releases every touch | `Trackwright_Bridge.js:863-871` | confirmed (real script under node) | validate before touching; release every touched control on `transport.stop` and in `mOnDeactivate` | S |
| I-08 | low | Write failures that are not timeouts ("closed the connection without answering", an `OSError` after `sendall`) carry no `outcome`, so a client may retry | `bridge.py:325-330` | confirmed (code) | add `op` and `outcome: unknown` for write ops | S |
| I-09 | low | `events` empties the script's buffer on every read but is classified as a read, and all clients share it: a lost answer or another client's `poll_changes` drops events | `ops.py:9`; script `:656-662` | confirmed (code) | read by sequence (`since: n`) from a ring buffer | M |
| I-11 | low | State that only grows or is lost when the server restarts: `session_changes`, `_import_baselines`, `_export_solo` | `host.py:71`, `core/base.py:125-128` | confirmed (code) | bounded deque; entries with a time to live; persist the solo plan or return it to the caller | S |
| I-15 | low | `remove_selected_track` only checks the selection among mixer channels: a folder or marker track selected at the same time would also be removed | `core/commanding.py:193-200` | suspected | document the limit, or require the user's confirmation in the dry run | S |
| S-03 | low | The script's reassembler still has the behaviour Python fixed in the first review: a stray frame with another count deletes the legitimate assembly, and a full table refuses new messages | `Trackwright_Bridge.js:471-483` | confirmed (code) | mirror `protocol.Reassembler` | S |
| S-04 | low | Four `da.channels` requests in one idle tick can mean about 7,000 DirectAccess calls and stall Cubase's interface on large projects | `Trackwright_Bridge.js:29,817-850` | suspected (performance) | a budget per tick weighted by the cost of each op | S |

### 2. Workspace, renders and files

| ID | Sev | Finding | Location | Status | Fix | Effort |
|---|---|---|---|---|---|---|
| D-01 | high | Symbolic links in the workspace's subfolders let renders, previews and the analysis cache be written outside `Trackwright/`. With `Trackwright/renders` linked to an outside folder, `render(dry_run=false)` reported a path inside the workspace and wrote both files outside. The module promises "no symbolic links leading out", but only `Trackwright/` itself is checked and `Workspace.file()` is not used for subfolders | `workspace.py:136-143`; `core/rendering.py:213-217,245,442-455`; `core/analyzing.py:255`; `analysis/cache.py:59,83,107` | confirmed (reproduced) | `Workspace.subfolder(name)` that refuses a link or a folder that does not resolve inside the workspace; use it for renders, previews, analysis and reports | S |
| D-02 | high | The final-QC report writes through a `Trackwright/` that is a symbolic link (renders refuse it with `NO_WORKSPACE`, the report does not). Two QC runs in the same second also overwrite the first report | `core/qc.py:371-391` | confirmed (reproduced) | one `_require_workspace()` helper using D-01's checks; unique report names | S |
| D-06 | medium | Renders and previews can overwrite an existing file, despite "never overwritten": the name is chosen minutes before the file is published with `Path.replace()`. A pre-existing file was replaced; two renders with the same name in parallel would replace each other | `renders.py:101-108,161,219,231`; `core/rendering.py:217,444` | confirmed (reproduced) | publish with `os.link` (or `O_CREAT\|O_EXCL`) and take the next number on `FileExistsError`; same for the provenance | S |
| D-07 | medium | `state.json` loses updates under concurrent calls: 30 threads recording items kept 3 of them. Lost records mean duplicates or orphaned tracks and plugins on a re-run | `workspace.py:182-199`, `core/workspacing.py:163-187`, `renders.py:284-314` | confirmed (service level; concurrent MCP requests likely, not observed) | a per-workspace lock (thread lock plus `fcntl.flock` on `Trackwright/.lock`) around every read-modify-write, also for `hashes.json` | S |
| D-18 | low | A failure after the render WAV is published and before its provenance is written leaves an orphan that `list` cannot see and that takes the name for good | `core/rendering.py:256-278` | confirmed (code) | publish both together, or remove the WAV on error | S |
| D-16 | low | Some errors leak as `INTERNAL_ERROR` or block a whole list: a non-UTF-8 `profile.toml`, an unreadable sidecar aborting the library scan, one corrupt provenance failing `render list` and `effect_plan` | `workspace.py:206-208`, `core/profiling.py:76-82`, `library.py:97`, `core/rendering.py:487`, `core/effects.py:99` | confirmed (code) | catch `UnicodeDecodeError`/`OSError` and map them; in lists, report the item instead of raising | S |
| D-17 | low | `_earlier_effects` follows `state.json` keys as paths: an absolute or `..` key reads files outside the workspace (read-only) | `core/effects.py:93-99` | confirmed (code) | `space.file(item.key)`, skipping on `BAD_REQUEST` | S |
| I-14 | low | The project-folder guess counts any open file under a folder named `Audio`: library sounds kept in such a folder make save, export and import verification "ambiguous" | `launcher.py:30,163-176` | suspected | require a sibling `.cpr`, or leave out the library folders | S |

### 3. Truthful results and licences

| ID | Sev | Finding | Location | Status | Fix | Effort |
|---|---|---|---|---|---|---|
| D-03 | high | An export `confirm` before the file exists restores the solo and forgets it (`not_found`); a later `confirm` says `done, verified: true` with no solo information. In real use the user then exports the full mix and renders are built from the wrong audio. A server restart between `start` and `confirm` also loses the record | `core/exporting.py:79-82,198,233-235` | confirmed (simulator) | restore only when files are found, or on `cancel`; keep the record after `not_found`; a note when the record is unknown; no `verified` when solos changed that this confirm cannot account for | M |
| D-04 | high | The library offers a sound whose licence is blank or a placeholder: `"   "` passes `min_length=1` and is then stripped to `""`; `"N/A"` is offered. The credits then skip that sound | `library.py:31-48` | confirmed (reproduced) | strip before validating; refuse empty and placeholder licences; consider requiring a source or URL | S |
| D-05 | high | `cubase_final_qc` returns `verdict: "pass"` when no objective check ran (no targets, or only targets with unpublished values) | `core/qc.py:273-283` | confirmed (reproduced) | `verdict: "no_checks"` and a `checked` count | S |
| D-08 | medium | Credits merge different sounds with the same title: two "Whoosh" sounds, CC-BY-4.0 by Alice and CC-BY-3.0 by Bob, gave one credit; Bob's required attribution is missing | `workspace.py:243-246` | confirmed (reproduced) | key by the source file (SHA-256 or library path) | S |
| D-09 | medium | The licence in the credits is whatever the agent recorded; nothing ties it to the library sidecar, and `clip`/`bed` renders accept any file, including sounds the check refused | `workspace.py:236-253`, `core/workspacing.py:170-172`, `renders.py:61-80` | confirmed (design) | when the source is in a library folder, read its sidecar, refuse it when missing or invalid, store licence and attribution in the provenance, and build the credits from the provenance | M |
| D-12 | medium | `cubase_final_qc` is annotated read-only but writes files with `report=true`, with no dry run; the analysis tools write the cache under `READ` without saying so | `server.py:592-601`; `core/qc.py:234,286` | confirmed | annotate as a write or move the report to its own action with a dry run; document the cache writes in the descriptions | S |
| D-13 | medium | QC passes bit rates and codecs it never checked: Apple's 64 kbps minimum is for mono (128 for stereo), so a 96 kbps stereo MP3 passes; the codec comes from the extension, so a WAV renamed `.mp3` passes | `delivery.toml`; `core/qc.py:139-146`; `analysis/qc.py:91-93` | confirmed (code) | bit-rate limits per channel count; codec from the file's format, with an extension mismatch flagged; the ±2 % tolerance in `expected` | M |
| D-14 | medium | `level` and `duck` renders place their gains with `start` (default `"0"`), and the level object is not tied to its voice: a plan for voice A can be applied to voice B, or to an export that starts at 60 s, with every gain 60 s off; the import then checks the same wrong position | `core/rendering.py:180,208,396`; `core/leveling.py:42-49` | suspected (realistic misuse) | put the file's SHA-256 and start in the level object; refuse a mismatch; make `start` required | S |
| D-11 | medium | Protected ranges are enforced only by skill text. `cubase_edit_range` and the `level`, `gain` and `clip` renders ignore them, and ducking with `use_protected` silently uses none when the project folder is ambiguous | `core/ducking.py:128-130`, `core/profiling.py:94-95`, `core/ranges.py` | confirmed (code) | refuse with `PROTECTED_RANGE` (override flag) in `edit_range` and `render`; a note or an error when `use_protected` cannot read the episode profile | M |
| D-15 | medium | Profile writing and validation gaps: `write_episode` accepted `show="../../etc/passwd"` and every later `resolve` then fails; a show silently replaces a built-in delivery profile; absurd values pass (`sample_rates=[-5,0]`, minimum bit rate above the maximum); the apply step does not compare with the `before` the user approved | `core/profiling.py:144-185`, `workspace.py:102`, `profiles.py:85-90,204` | confirmed (reproduced) | validate the show name; a note when a built-in is replaced; positive rates and min ≤ max; an `expected_before_sha256` argument that refuses with `CHANGED` | S–M |
| D-10 | medium | Cached analyses outlive changes to the algorithms: the key has a fixed `CACHE_VERSION = 1`. TW-1616 changed silence and speech results one day after the cache arrived; files analysed before still get the old silences, and those drive real cuts | `analysis/cache.py:27,50-52` | confirmed (git history) | a version per analysis kind in the key, bumped whenever results change, with a test that fails when analysis code changes without a bump | S |
| A-17 | low | A cache entry may not match its hash: the file is hashed before it is read, so a file rewritten in between is stored under the old hash | `core/analyzing.py:229-235` | suspected | check size and `mtime_ns` again after computing; skip storing if they changed | S |
| D-19 | low | The speech memo is not thread-safe (`pop(next(iter(...)))` from several threads) | `core/ducking.py:91-98` | suspected | a lock | S |
| D-22 | low | The library scans every folder twice and reads every sound's header on every search; hidden folders are not skipped; a symbolic link pointing outside the library is offered under its in-library path | `library.py:80-109` | confirmed (reproduced) | cache by folder times; skip dot folders; require links to resolve inside the root | S |

### 4. Audio analysis

| ID | Sev | Finding | Location | Status | Fix | Effort |
|---|---|---|---|---|---|---|
| A-01 | high | Crossfaded bed seams drop musical time: the overlap blends the audio before `loop.end` with the audio after `loop.start`, which are `fade` seconds apart, so every seam shifts the beat by the crossfade. With a 0.25 s fade (the one `find_loops` suggests at 120 BPM), clicks on a 0.5 s grid land on the off-beat after the seam. The equal-power curve also adds about +3 dB on an aligned loop. The existing test uses a 0.01 s fade | `analysis/music.py:389-414` | confirmed (reproduced) | crossfade the audio after `loop.end` (fading out) against the audio after `loop.start` (fading in); stop subtracting `fade` per seam; equal-gain curve for aligned loops | M |
| A-02 | high | `plan_bed` never returns when the loop is not longer than the crossfade: each repeat adds `loop.seconds - fade ≤ 0`, and the list grows without end. `BedSpec` accepts these values, so `cubase_render` can hang the server | `analysis/music.py:392-394`; `core/rendering.py:79-85` | confirmed (probe killed after 5 s) | refuse `loop.seconds <= fade` in `plan_bed` and `BedSpec`; compute the repeats directly | S |
| A-03 | medium | Times drift at 22.05 and 11.025 kHz: a 10 ms frame is rounded to 220 samples but converted back as exactly 10 ms. A burst at 3,500 s is detected at 3,507.94 s; speech regions drive silence cuts, ducking and leveling | `analysis/speech.py:105,169,174`, `leveling.py:89`, `voice.py:157`, `loudness.py:118` | confirmed (reproduced) | carry the real frame length (`frame / rate`), as `reader.measure` already does | S |
| A-04 | medium | True peak reads too high at the 10 s block edges: each block is oversampled as if zeros followed it. A 20 Hz cosine at 0.95 measured +0.64 dBTP in blocks and −0.44 on the whole file (a false over of 1.08 dB). It feeds the QC ceiling and the limiter decision. A soft-limited speech master showed no error | `analysis/loudness.py:133-137` | confirmed (reproduced) | keep the last samples of each block for the next one and report only outputs whose filter support is complete | S |
| A-06 | medium | One NaN or infinite sample silently corrupts the results: with one NaN at 2 s of a 20 s file, the integrated loudness comes only from the blocks before it; speech detection reads −240 dB everywhere after it; one `inf` gives an infinite true peak | `analysis/loudness.py:130-160`, `speech.py:115-125`, `reader.py:146-160` | confirmed (reproduced) | check `isfinite` per block and refuse with `BAD_AUDIO` and the time of the first bad sample | S |
| A-07 | medium | Music analysis loads the whole file and its spectrogram: 3.35 GB peak for 10 minutes of stereo at 48 kHz, growing linearly (about 27 GB at 80 minutes, while `[analysis] max_seconds` allows 4 h). The streaming readers stay at 0.18–0.39 GB for 20 minutes | `analysis/music.py:97-102,170-191` | confirmed (measured) | spectrogram in chunks or in float32; or a lower length limit for the music tools | M |
| A-08 | medium | `render_bed` slows down quadratically: each piece concatenates the whole output again. A 40-minute bed from a 30 s loop takes 19.8 s and about twice 1.84 GB at peak | `analysis/music.py:405-413` | confirmed (measured) | preallocate the output and write each piece in place | S |
| A-12 | medium | The same algorithms are written several times with different details: five block readers with their own pending buffers (A-03 and A-06 must be fixed in each), the K-weighting loop twice, three `_db` functions, three mono-downmix RMS helpers, three tables of audio suffixes that disagree; `k_power_bins` and `voice._read` call soundfile directly, so read errors are not mapped to `BAD_AUDIO` | `analysis/` | confirmed (code) | one `iter_frames(path, frame_seconds)` with exact times, finiteness check and error mapping; one `dsp.py` for dB, LUFS and K-weighting | M |
| A-09 | low | Voice diagnostics crash at 8 kHz or below (a band filter above Nyquist): a raw `ValueError` instead of `BAD_AUDIO` | `analysis/voice.py:122,162` | confirmed (reproduced) | skip the bands above Nyquist and report them as not measurable | S |
| A-10 | low | Channel weights assume 5.1 for any file with more than two channels: in quad, the fourth channel is treated as LFE (weight 0) | `analysis/loudness.py:78-81` | confirmed (reproduced) | 5.1 weights only for six channels; otherwise 1.0 or a refusal | S |
| A-11 | low | A bed can be longer than its target, despite "never exceeded": a 60 s target on a 120 s file gives the whole file, with a note saying "−60 s short" | `analysis/music.py:392-396`; `core/rendering.py:84,334-339` | confirmed (reproduced) | trim or fade to the target, or say clearly that it is longer | S |
| A-13 | low | Docstrings the code does not match: "every sample exactly zero" for a test at −120 dBFS; short-term "−inf where digital silence"; "power per sample" for 10 ms bins; a default `rate=48000` that hides a missing argument | `reader.py:56`, `loudness.py:57`, `leveling.py:163`, `voice.py:426`, `core/analyzing.py:132` | confirmed | correct the texts; remove the default | S |
| A-14 | low | `refine_end` recomputes the whole-file envelope for every loop candidate, including candidates later dropped as duplicates (2.3 s on a 3-minute file) | `analysis/music.py:211-212,277` | confirmed (measured) | compute it once; deduplicate before refining | S |

### 5. Configuration and infrastructure

| ID | Sev | Finding | Location | Status | Fix | Effort |
|---|---|---|---|---|---|---|
| I-07 | medium | The socket folder follows `$TMPDIR`: a client that starts `serve` without it looks in `/tmp/trackwright-<uid>`, does not find the running bridge and starts a second one, which fails on the MIDI port check | `config.py:28-31` | confirmed (`env -i`) | on macOS use the per-user temporary folder from `os.confstr` (checked to work without `$TMPDIR`) | S |
| I-10 | low | `prepare_socket_dir` raises a raw `FileExistsError` for a dangling symbolic link (the first review's I-11 fix is incomplete) | `bridge.py:91-93` | confirmed | `lstat` before `mkdir` | S |
| I-12 | low | The installer leaks its `.tw-*.js` temporary file in Cubase's script folder if `chmod` or `replace` fails | `cubase/__init__.py:83-86` | confirmed (code) | remove the temporary file on failure | S |
| X-04 | low | Timing settings are fixed and scattered: `settle_timeout = 1.0` (which decides I-01 and I-02) is not configurable, and `CONTROLS_TIMEOUT`, `SAVE_WAIT_SECONDS`, `STALL_SECONDS`, `READ_TIMEOUT`, `MIN_WRITE_BUDGET`, `BUSY_PROBES`, `SUBPROCESS_TIMEOUT` live in separate modules; `cli.make_service` returns `Any` | various | confirmed | one `Timing` dataclass (optionally a `[timing]` section); type `make_service` | S |

### 6. Simulator

| ID | Sev | Finding | Location | Status | Fix | Effort |
|---|---|---|---|---|---|---|
| F-02 | medium | Every state change in the simulator (selection, cursor, locators, controls) lands at once, while real Cubase reports them later. This is why I-01, I-02 and I-04 passed the whole suite | `fake/writes.py:13-34`, `fake/editing.py` | confirmed | lag and failure options (`lag_selection`, `lag_cursor`, `drop_next(op)`) and tests that use them | M |
| F-01 | medium | The conformance test against the real script only covers reads (17 cases): `setDisplay`, preset ops, `sel.step`, `transport.setTime/setTempo`, `cmd.run`, `auto.control`, `da.convert`, `events` and `ping` are not compared. 31 extra cases found no drift today | `tests/script/test_conformance.py:77-95` | confirmed | add those cases so the current agreement is enforced | S |
| F-03 | low | The simulator reports a different `base` than the script for `scope="mixer"` (nothing reads it yet) | `fake/core.py` `_guard` | confirmed | mirror the script | S |
| F-04 | low | The simulator can never reach the script's edit-lock refusal | `fake/core.py` | confirmed | a `Param.edit_lock` field | S |
| F-05 | low | `_apply_transport_move` has complexity D(22) | `fake/editing.py:130` | confirmed (radon) | a dispatch table per key | S |
| F-06 | low | `FakeCubase` is not thread-safe, but `serve --simulate` runs tools in threads | `fake/core.py` | confirmed (code) | a lock in `FakeCore.call` | S |

### 7. Tests

| ID | Sev | Finding | Location | Status | Fix | Effort |
|---|---|---|---|---|---|---|
| T-01 | high | 17 MCP tool wrappers never run, so nothing checks that their arguments reach the service. Replacing `dry_run=dry_run` with `dry_run=False` in `cubase_plugin_preset` (a Cubase write), `cubase_render`, `cubase_preview` or `cubase_profile` would pass every test; so would swapping `start` and `end` in `cubase_track_edges` | `server.py:269,390,500,523,589,617,641,661,682,709,735,774,801,819,842,908,969` | confirmed (coverage) | one parametrised contract test over every tool with a spy service that records the method and its arguments; a second case checks that every write tool called without `dry_run` receives `dry_run=True` | S |
| T-02 | medium | The import guard sorts render problems by words in the message: `"names" in p` also matches a missing source called `host-names.wav` and refuses a usable render; the "provenance names another file" case has no test; rewording a message silently disables the guard | `core/importing.py:203`; `renders.py:266` | confirmed | structured problem codes (`RENDER_CHANGED`, `NAME_MISMATCH`, `SOURCE_GONE`, `SOURCE_CHANGED`) and a test for each | S |
| T-03 | medium | The analysis cache keys list their parameters by hand and only `min_seconds` is tested for a miss: dropping `threshold_db` or `padding_seconds` from the key would serve silences computed with other criteria, and silence trimming plans cuts from them | `core/analyzing.py:108-117,293-303`; `test_analysis_cache_tw1608.py:139` | confirmed (reasoned mutant) | build the key from `dataclasses.asdict(criteria)`; a parametrised test where each criterion alone misses the cache | S |
| T-05 | medium | The QC bit-rate checks and the delivery-plan error paths never run: every QC test uses WAV, so `bitrate_checks` returns at once; the ±2 % tolerances, the "under the recommended" warning, a silent master, a fader at −∞, no output channel and both post-fader slots taken are untested | `core/qc.py:139-148,160,285,300,303,324,347` | confirmed (coverage) | unit-test `bitrate_checks` around each boundary; one compressed QC case; each `delivery_plan` refusal against the simulator | S–M |
| T-06 | medium | The Hypothesis property for silence detection checks almost nothing: 268 of 300 examples find no silence, and the assertions are inside `for silence in found`; it never checks that each silence is quiet or that each long quiet run is found | `tests/unit/test_analysis.py:228-246` | confirmed (probe) | generate runs of quiet and loud windows; assert soundness and completeness; raising `min_seconds` never adds silences | M |
| T-07 | low | 45 bare `pytest.raises(PreconditionFailedError/PolicyError)` without checking the code, several inside loops: swapping the `ANALYSIS_DISABLED` and `WORKSPACE_DISABLED` checks would pass | e.g. `test_leveling_tw1622.py:170-187`, `test_effects_tw1621.py:132,136,180`, `test_service_writing.py:219-223,266` | confirmed | assert `.code` everywhere and `match=` in the loops | S |
| T-08 | low | `parse_seconds` accepts out-of-range fields and non-ASCII digits (`"1:75"` → 135, `"0:99:99"` → 6039, `"٣"` → 3.0); these times feed `edit_range`, a destructive tool | `core/timefmt.py:11-21` | confirmed (probe) | minutes and seconds below 60, ASCII digits only; a property test of the format/parse round trip | S |
| T-09 | low | Tautological or empty assertions: `create() == missing() or missing() == []`; a value compared with the same function that produced it; `all(...)` over a list that can be empty | `test_workspace.py:48`, `test_service_analysis.py:169`, `test_music_tw1617.py:58` | confirmed | assert literal values and minimum counts | S |
| T-10 | low | Untested branches: 60 Hz hum (only 50 Hz is injected), the `moderate` click grade, music without a beat, a loop or an ending | `analysis/voice.py:126-127,245,280`, `core/music.py:41-45` | confirmed (coverage) | a 60 Hz case and noise/drone music cases | S |
| T-11 | low | New tests rely on behaviour only the simulator models (event edges, control binding lag, solo restore) without saying so, unlike the `test_service_*` files | `test_track_edges_tw1610.py`, `test_export_solo_tw1605.py`, `test_automation_binding_tw1616.py`, `test_render_tw1606.py` | confirmed | the same docstring note, linked to the verification log | S |
| T-12 | low | The default suite creates real CoreMIDI virtual ports, visible to the whole system and to Cubase if it is running, and waits a fixed 0.2 s before sending | `test_coremidi.py:138-201` | confirmed | a `coremidi` marker (on in CI); poll instead of sleeping | S |
| T-13 | low | Repeated helpers instead of shared fixtures: `Launcher` ×13, a `project` fixture ×9, a service factory ×12, synthetic signal helpers in about ten files with slightly different levels | `tests/unit/` | confirmed | `tests/audio.py` and `conftest` fixtures | S–M |
| T-14 | low | Test files named in three styles (by mixin, by issue, by technique) | `tests/unit/` | confirmed | name new files by module or tool; keep TW ids in docstrings | S |
| T-15 | low | About 4 s of the suite wait for real timeouts; mutation runs multiply it | `test_mutation_host.py`, `test_delivery_plan_tw1613.py::test_refusals` | confirmed (durations) | inject a clock in the host client's deadlines | M |
| T-16 | low | Untested render paths: cleanup when `write_audio`/`write_provenance` fail, `mix_range` with a source starting after the range, `range_level_db` returning `None`, the hidden-file filter | `renders.py:188-191,208,220-222,232-234,280` | confirmed (coverage) | tests mirroring `test_a_failed_render_leaves_nothing` | S |

### 8. Architecture and organization

| ID | Sev | Finding | Location | Status | Fix | Effort |
|---|---|---|---|---|---|---|
| X-01 | medium | `CubaseService` is made of 20 mixins (a 27-class MRO, 177 methods), and the mixins inherit from each other for reuse (`EffectsMixin(TransitionMixin)`, `QualityMixin(Profiles, Analyzing, Reading)`, `ImportMixin(ExportMixin(RangeMixin))`). File-only podcast tools share one object with the tools that drive Cubase's interface, and the safety primitives (select, cursor, locators, cleanup) are spread between `base` and `project` | `core/` | confirmed | see "Proposed structure" | L |
| X-02 | medium | `server.py` is one 1,010-line `build_server` with 49 closures (`noqa: PLR0915`); `models.py` has 84 classes in 1,019 lines and repeats `start`/`start_seconds`/`end`/`end_seconds` in about eight models | `server.py`, `core/models.py` | confirmed | per-group `register_*` modules; per-group model modules with a shared time-span base; shared `Annotated` aliases | M |
| D-21 | medium | The "project folder → workspace → exists → subfolder" sequence is written by hand in seven places with different checks (which is how D-02 happened); file and path checks are duplicated with drift in four places; `_resolve_profile` (C 20) mixes loading, show choice, merging and notes | `core/rendering`, `qc`, `workspacing`, `profiling`, `effects`, `importing` | confirmed | `workspace_for_write(sub)` and `audio_file(path)` helpers on the service base; split `_resolve_profile` | M |
| X-03 | low | Name pairs `core/{qc,ducking,leveling,music}` and `analysis/{qc,ducking,leveling,music}`; `analysis/cache.py` imports `trackwright.workspace`, breaking "analysis knows nothing else"; the top-level package mixes transport with project-file domains. No circular imports | various | confirmed | see "Proposed structure" | M |
| A-16 | low | High complexity: `voice.hum_finding` D(28), `music.find_loops` C(20), `ducking.plan_spans` C(20), `leveling.level_voice` C(16); unnamed thresholds in `voice.py` | `analysis/` | confirmed (radon) | split them; named constants with their source | M |
| D-20 | low | Dead code: `PROTECTED_TAG_TOOLS`, `Transport.TIME_BARS`, `policy.describe()` (tests only, while `reading.py:56-59` rebuilds the same mapping), `music.nearest_zero` and `ZERO_SEARCH`, `installer.STEPS`, `profiles.Layer` | `core/writing.py:44`, `core/tags.py:39`, `core/policy.py:112`, `analysis/music.py:43,194-205` | confirmed (grep) | delete, or use (`describe()` in `StatusOut`) | S |

### 9. Repository and tooling

| ID | Sev | Finding | Location | Status | Fix | Effort |
|---|---|---|---|---|---|---|
| R-01 | medium | The CHANGELOG's "Unreleased" section stops at TW-1605 and says "36 tools"; TW-1606 to TW-1624 are missing and the server has 49. The plugin's `.mcp.json` pins `trackwright==0.5.0`, whose tools the newer skills do not have (known release blocker) | `CHANGELOG.md:9`, `plugins/claude-code/.mcp.json` | confirmed | bring the CHANGELOG up to date; release with TW-1634 | S |
| R-02 | low | Mutation testing covers only the six safety modules of the first review and is not run in CI | `pyproject.toml [tool.mutmut]`, `Makefile:51`, `.github/workflows/` | confirmed | see the mutation plan | M |
| R-03 | low | The PEP 758 `except A, B:` form (five places) breaks radon, vulture and pylint on older interpreters; three of them are redundant, since `soundfile.LibsndfileError` is a subclass of `RuntimeError` | `exports.py:47`, `library.py:75`, `analysis/reader.py:90`, `analysis/cache.py:67,91` | confirmed | `except RuntimeError:` in the three redundant places; run the static tools with `uvx --python 3.14` | S |
| R-04 | low | Four direct dependencies have patch updates | `uv.lock` | confirmed | `uv lock --upgrade-package` with the suite | S |

## Mutation testing

### Pilot on the new modules

mutmut 3.8.1 on a clone, with six of the new modules (`workspace`, `renders`, `profiles`, `library`, `analysis/detect`, `analysis/leveling`) and their test files, six workers, about 80 s.

| Module | Mutants | Survived | Not reached by the selected tests |
|---|---|---|---|
| `workspace.py` | 323 | 69 | 136 |
| `renders.py` | 435 | 72 | 151 |
| `profiles.py` | 132 | 38 | 0 |
| `library.py` | 122 | 32 | 0 |
| `analysis/detect.py` | 206 | 27 | 0 |
| `analysis/leveling.py` | 425 | 74 | 0 |
| **Total** | **1,643** | **312** (+2 timeouts) | **287** |

1,042 of the 1,356 mutants reached by the selected tests were killed: **77 %**. The unreached ones are functions tested from other files (`credits_of`, `credits_markdown` in the effects tests, `mix_range` and `range_level_db` in the preview tests); the next run has to select those files too.

Survivors that matter:

- `renders.render_file`: the temporary file created with `dir=None` (in the system temporary folder instead of the destination) survives. `os.replace` across volumes would then fail or stop being atomic, and the projects live on another volume (`/Volumes/Data`). No test checks where the temporary file goes.
- `State.find`: `kind == k and key == x` → `or` survives, so a lookup by kind and key could return another item.
- `level_voice` (39 survivors), `find_silences` (15), `library.scan` (14): mostly bounds and constants that no test pins down.
- Many survivors replace an error message with `None`: the messages that reach the MCP client and the model are not asserted. These are cheap to kill with `match=`.

### Plan

1. **Next modules, in order:** `core/importing.py` (render guard, T-02), `core/analyzing.py` and `analysis/cache.py` (keys, T-03), `core/timefmt.py`, `core/ranges.py`, `core/writing.py` and `core/base.py` (the destructive paths, still pending from the first plan), `core/exporting.py`, `core/rendering.py`, `core/qc.py` with `analysis/qc.py` and `analysis/delivery.py`, then `analysis/ducking.py`, `speech.py` and `loudness.py`. Mark equivalent mutants on tuned constants with `# pragma: no mutate` rather than chasing them.
2. **Keep out:** `server.py` (T-01's spy test covers it more cheaply), `fake/`, `coremidi.py`, `transport.py`, `cli.py`, `launcher.py`, `installer.py`.
3. **Test selection per module**, including the files that test it indirectly; cache the expensive voice fixtures per session.
4. **CI:** a separate workflow, nightly and on demand, with a time cap; on pull requests, only the modules that changed. A checked-in baseline of the reviewed equivalent survivors; the job fails on a new survivor, or when the kill rate (leaving out message-only mutants) drops below 85 % for the safety modules or 75 % for the analysis modules. These thresholds are a proposal to confirm after the first full run.

## Proposed structure

The transport (bridge, host, protocol) is solid. The weak point is how the domain drives Cubase's interface state: the primitives are not verified, not mutually exclusive, and their cleanup is fragile. A target structure, reached gradually with `CubaseService` kept as a thin façade so tool names and tests do not change:

1. **`CubaseSession`** (from `ServiceBase`): host, session pinning, the operation lock, and verified primitives (`select` and `move_cursor`/`set_locator` that raise when the change does not land, a `cleanup()` context that keeps the original error, state snapshot and restore).
2. **Cubase tools** as classes composed with a session, not chained mixins: reading, writing, ranges, automation, exporting, importing, commands, presets, project. Two-phase tools keep their state by uid and session.
3. **Podcast tools** (QC, ducking, leveling, effects, transitions, rendering, profiles, library, workspace) depending on `analysis/` and a small project-files port, not on the session, except to resolve a track.
4. **IPC** (protocol, ops, transports, host, bridge) and **application** (cli, installer, launcher, doctor, config) in their own packages.
5. **Server:** one `register_*` module per group, with its models.

This is not a prerequisite for the fixes: phases 1 to 4 of E17 can be done on the current structure, and the shared helpers they introduce (verified primitives, operation lock, workspace helper, frame reader) are the first steps of the move.

## Strengths

1. **Write safety from E14 holds:** writes are never retried, every error carries an explicit outcome, the pinned session reaches the script, which refuses a stale write, and the policy is checked before every write.
2. **The IPC layer is hardened:** a private socket folder with ownership, mode and link checks; the socket deleted only by its own bridge; bounded sizes and timeouts; MIDI ports created after the liveness check.
3. **The simulator is kept honest** by running the real ES5 script under node; 31 extra cases found no drift, and the 57 command keys match.
4. **The analysis is careful about its sources:** K-weighting designed for each rate (−20 dBFS read as −19.95 to −20.01 LUFS from 8 to 96 kHz), gating and LRA as in BS.1770-4 and EBU Tech 3342, flat memory in the streaming readers, a content-hash cache with an explicit `hit/stored/off` state, and thresholds traced to observed evidence.
5. **Render provenance and delivery profiles are solid:** source and render SHA-256, the position and the replaced track; misaligned or changed renders are refused before any dialog opens; a delivery value cannot exist without a cited source.
6. **Strong tests where they exist:** the ducking envelope property (3,000 random cases held every promise), signal-level oracles (gains to 1e-7, EBU cases), adversarial file-system tests, isolated `HOME`/`TMPDIR`, warnings as errors and strict xfail.
