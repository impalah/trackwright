# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What this is

**Trackwright** is an independent MCP server for controlling DAWs. The only implementation today is **Cubase** (15.0.20+, verified on Cubase Elements 15.0.30, macOS 27.2 Apple Silicon). Package and executable: `trackwright` (latest release 0.5.1 (tag `v0.5.1`, published on PyPI by the user), requires Cubase script 1.6.3; Claude Code plugin in `plugins/claude-code/`; release procedure in `docs/development.md`). License AGPL-3.0-or-later. Author: impalah.

Chain: `MCP client ──stdio──► trackwright serve ──Unix socket──► trackwright bridge ──virtual MIDI (SysEx "TW")──► Cubase MIDI Remote script (Trackwright_Bridge.js)`.

- `serve` autostarts the bridge if it is not running (`[bridge] autostart`, flock lock).
- The bridge owns the two virtual ports `Trackwright To Cubase` / `Trackwright From Cubase`, created with CoreMIDI through `ctypes` (`coremidi.py`, pure Python, nothing to compile). The mido + python-rtmidi transport (`transport.py`) is kept on purpose for Windows or as a fallback (`[bridge] backend = "rtmidi"`); its dependencies are commented out in `pyproject.toml`. **Do not delete the rtmidi code.**
- The Cubase script is ES5 JavaScript shipped inside the package (`src/trackwright/cubase/Trackwright_Bridge.js`).

## Commands

The `Makefile` wraps the usual tasks through uv (`make help`): `make check`, `make test`, `make build`, `make dist-check`, `make doctor`, `make clean`… The underlying commands:

```sh
uv sync
scripts/check.sh                 # ruff check + ruff format --check + mypy strict + pytest with coverage (>= 95 %)
uv run pytest tests/unit/test_docs.py   # documentation consistency
uv run trackwright doctor        # read-only check of the whole chain against the real Cubase
uv build                         # dist/ (wheel + sdist); check with: uvx twine check --strict dist/*
```

CI: `.github/workflows/ci.yml` (GitHub Actions, macOS) runs the same gates on every push and PR.

Integration tests against the real Cubase are opt-in: `TRACKWRIGHT_INTEGRATION=1` (reads), plus `TRACKWRIGHT_ALLOW_WRITES=1 TRACKWRIGHT_TEST_TRACK="POC-TEST"` (reversible writes). See `docs/development.md`.

## Code map

- `cli.py` (commands), `installer.py` (`trackwright setup`), `doctor.py`, `config.py` (TOML + pydantic, `~/.config/trackwright/config.toml`), `launcher.py` (bridge and Cubase launchers).
- `protocol.py` (SysEx framing), `coremidi.py` / `transport.py`, `bridge.py` (daemon + client), `host.py`, `hostport.py`, `ops.py` (script operations: read vs write allowlist).
- `core/`: `CubaseService` built from mixins (reading, writing, commanding, automation, project, settings, ranges, exporting, importing, saving, presets, lifecycle, and the podcast ones), on `ServiceBase`, which holds a `session.CubaseSession` (calls, operation lock, pinned session, cleanup); `timing.py` (every wait), `policy.py` (write policy), `models/` (outputs, one module per group), `refs.py`. The podcast mixins are named for what they do (`duck_planning`, `level_planning`, `music_analyzing`, `final_checking`), not like their `analysis/` modules.
- `server.py` (instructions, `build_server`) and `tools/`: the 49 `cubase_*` MCP tools, one `register()` per group, shared argument types in `tools/common.py`. `commands.py`: Cubase commands with their observed class (`direct`, `dialog`, `confirm`, `ui_selection`, `unknown`); keys must match `COMMANDS` in the script.
- `workspace.py`: the `Trackwright/` folder inside a project folder (TW-1602): layout, paths that cannot escape it, `state.json` (what skills created) and `profile.toml` (episode); writing needs `[workspace] enabled`. Atomic writes and file locks are in `fileio.py`.
- `profiles.py` + `delivery.toml`: show (`~/.config/trackwright/shows/`), episode and delivery profiles, resolved built-in < show < episode (TW-1607); every delivery value must be covered by a cited source; `core/profiling.py` is the `cubase_profile` tool.
- `library.py`: the licensed audio library (TW-1620): `[library] folders`, a `<file>.toml` sidecar per sound with its licence (a sound without one is never offered), scan, check and search; `core/librarying.py` is the `cubase_library` tool, and `trackwright library` the CLI.
- `renders.py`: processed audio in `Trackwright/renders/` (TW-1606): 32-bit float WAV plus a provenance `.json` (source and render SHA-256, process, project position, replaced track), never overwritten; `core/rendering.py` is the `cubase_render` tool, and `cubase_import_audio` checks a render's position and records its track in `state.json`.
- `analysis/`: audio analysis with numpy, scipy and soundfile (window levels, noise floor, silences; BS.1770 loudness and true peak in `loudness.py`, TW-1603; voice activity in `speech.py`, TW-1604; dialogue leveling in `leveling.py`, TW-1622; voice diagnostics in `voice.py` (reading) and `voice_findings.py`, TW-1623; music in `music.py` and beds in `bed.py`, TW-1617; AAC decoded with macOS `afconvert`) on exported files; knows nothing about Cubase.
- `plugins/claude-code/`: the Claude Code plugin (skills `podcast-session-audit`, `podcast-dialogue-leveling`, `podcast-final-qc`, `podcast-delivery`, `podcast-music-ducking`, `podcast-music-bed`, `podcast-section-transitions`, `podcast-sound-effects`, `podcast-voice-cleanup`, `podcast-silence-trim`, `noise-gate`, all following the contract of `docs/manual/07-skill-contract.md`; `.mcp.json` pins the package version); the repository root `.claude-plugin/marketplace.json` makes it a marketplace. `tests/unit/test_plugin.py` keeps them consistent.
- `fake/`: `FakeCubase` simulator, in layers (core, editing, automation, writes, reads) (tests and `serve --simulate`). Passing against it proves nothing about real Cubase.
- `experiments/twNNNN/`: throwaway probes against real Cubase, each with a README of what was observed.

## Project rules (from the user)

- **Toolchain: uv only.** Never pip, `uv pip`, venv, virtualenv, pipx, conda, poetry or requirements.txt. Never install anything globally; never use `sudo`.
- **Logging with loguru, to stderr.** Never write to stdout from `serve` (it is the MCP channel); CLI commands print JSON on stdout.
- **Quality:** ruff, mypy strict (src and tests), coverage ≥ 95 % (currently ~98 %). Code identifiers, logs and CLI messages in English.
- **Documentation is bilingual:** every document is English `X.md` plus Spanish `X.es.md`, updated together, each linking to its counterpart near the top; links stay in their language. `README.md` is also the PyPI page: no relative links there. `tests/unit/test_docs.py` enforces this, and that every tool, command key and config key is documented.
- **Issues** live in `docs/issues/` (epics E01–E13, issues TW-NNNN); every change starts from an issue and its commit cites it. Results observed in real Cubase go to `docs/verification.md` (+ `.es.md`).
- **Git:** remote `origin` = `git@github.com:impalah/trackwright.git` (branch `main`, tags `vX.Y.Z`). Commit and push only when asked; never force-push. Commit with
  `git -c user.name="impalah" -c user.email="impalah@gmail.com" commit`. **Never add `Co-Authored-By` lines (or any AI attribution) to commits or PRs.** Commit messages in English (since 2026-11-13; older ones are in Spanish).
- **Never invent results.** Do not claim a test ran, a Cubase behavior, a version or a measurement that was not observed. Keep "tested with Claude Code and Cubase" statements truthful; untested things (e.g. GitHub Copilot) are marked as such.
- **YAGNI on multi-DAW:** no DAW abstraction until a second DAW is real; the planned route is in `docs/architecture.md` ("Extension to other DAWs").

## Safety with the user's Cubase

- **Ask before** copying a script into `~/Documents/Steinberg/Cubase/MIDI Remote/Driver Scripts/Local/...`: show destination, content/version and the file it replaces. After installing, **Cubase must be restarted** (it does not reload scripts).
- Bump `SCRIPT_VERSION` in the script on every script change.
- Do not change Cubase or system settings, enable IAC or Accessibility, close/force-quit Cubase, inject into its process, open network ports, create MIDI loops, or send to "All MIDI Inputs" or physical devices.
- Do not save or overwrite projects unless the user asks (`cubase_save_project` needs `[writes] save`). Do not modify the user's project files on disk; the user cleans the test project. Use the disposable test project and its `POC-TEST` track for write experiments.
- **Never retry a write whose outcome is uncertain after a timeout.** A request is retried (after autostarting the bridge) only if it never reached the bridge (`details.sent=False`).
- Do not read personal projects or audio content beyond what the task needs; do not dump environment variables or credentials.
- Publishing (PyPI, any remote) is the user's decision and is done by the user with their own token.

## Cubase / MIDI Remote facts learned the hard way

- DirectAccess object ids are only valid within one script session; tools pin the session (`@operation`) and stop with `STALE_SESSION` if the script reloads mid-operation.
- Commands return no result: only `canPerform` and state read afterwards. Many act on the GUI selection/focus, which the API cannot see.
- DirectAccess operations run in the idle tick (~110 ms each); `hello`/`status`/`transport.get` answer in `mOnSysex` (ms).
- Dialog-opening tools (import audio, export mix, add track) are two-phase (`start` → user completes the dialog → `confirm`). The macOS file selector blocks Cubase, so requests time out while it is open.
- Cubase's display strings follow its UI language (the user's Cubase is in Spanish: `Activ.`/`Desact.`, "Edición" = slot param tag 4101 that opens the plugin editor).
- Locators cannot be set via the seconds display: move the cursor and use Set Left/Right Locator. Range edits use the Range tool + Select in Loop; single-track edits must handle the "auto-select events under cursor" preference.
- CoreMIDI delivers universal SysEx (`F0 7E …`) twice; Trackwright frames (`7D`) arrive once. Harmless.
- What the API cannot do: routing, reading track contents (events/audio/automation), completing dialogs, preset names.
