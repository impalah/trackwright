# Development guide

**English** · [Español](development.es.md)

## Rules

- **uv only.**
  - Dependencies: `uv add <package>`, or `uv add --dev <package>` for development ones.
  - Running: `uv run <command>`.
  - Forbidden: `pip`, `uv pip`, `python -m venv`, `virtualenv`, `pipx`, `conda`, `poetry` and `requirements.txt`.
- **Logging with loguru** (`from loguru import logger`).
  - The `logging` module is only touched in `trackwright/logs.py`, to redirect the dependencies' logging.
  - Nothing is ever written to stdout, which belongs to the MCP protocol under `serve`.
- **Mandatory quality:** ruff (lint and format, also on `experiments/`), mypy `strict` (on `src` and `tests`) and coverage ≥ 95%. pytest turns warnings into errors (an unclosed file or process fails the suite) and stops a test after 120 s (pytest-timeout). `uvx pre-commit install` runs ruff and mypy before every commit.
- **Contributing and security:** [CONTRIBUTING.md](../CONTRIBUTING.md) and [SECURITY.md](../SECURITY.md). Dependabot opens weekly update pull requests for `uv.lock` and the CI actions; runtime dependencies have an upper bound on the next major version.
- **Test conventions:** assert the error **code**, not only the exception class; wait for events (`tests.support.wait_for`), never a fixed `sleep`; shared doubles live in `tests/support.py` (with `Launcher`, `make_service` and `VirtualClock`, a clock for `HostClient` that reaches a timeout without waiting for it, TW-1721), `tests/audio.py` (synthetic signals), `tests/conftest.py` and `tests/unit/conftest.py` (fixtures `fake`, `service`, `project`) and `tests/script/node_harness.py`, so test modules should not import each other (some older ones still do). New test files are named by the module or tool they test (`test_timefmt.py`, `test_renders.py`), with the issue ids in their docstrings; the older `test_*_twNNNN.py` names stay. The framing has property-based tests (Hypothesis) and the Cubase script an ES5 syntax check (`tests/script/test_es5.py`).
- **Issues:** every change starts from an issue in [`docs/issues/`](issues/README.md), which is closed by its commit.

## Continuous integration

Every push to `main`, every tag and every pull request runs `.github/workflows/ci.yml` on GitHub Actions (macOS, because the default transport is CoreMIDI): `uv sync --locked`, `make check`, `make test-node`, `make build` and `make dist-check`. A red run must be fixed before publishing.

## Commands

The `Makefile` wraps the usual tasks, always through uv; `make help` lists them:

| Target | Does |
|---|---|
| `make sync` | `uv sync` |
| `make check` | lint, format check, mypy and tests with coverage (same as `scripts/check.sh`) |
| `make lint`, `make format`, `make typecheck` | ruff check, ruff fix + format, mypy |
| `make static` | radon (functions of rank D or worse) and vulture (dead code), on Python 3.14 because of the `except A, B:` form; not a gate (TW-1724) |
| `make test`, `make test-cov`, `make test-node` | tests, with coverage, only the Cubase script tests |
| `make test-integration`, `make test-integration-write TEST_TRACK=…` | against the real Cubase (opt-in; writes are reversible, default track `POC-TEST`) |
| `make build`, `make dist-check` | `uv build` into a clean `dist/`, and `uvx twine check --strict` |
| `make publish-test`, `make publish` | upload to TestPyPI or PyPI with `uv publish` (needs `UV_PUBLISH_TOKEN`) |
| `make doctor`, `make ping`, `make bridge`, `make bridge-status`, `make serve-sim` | run Trackwright |
| `make script-status`, `make script-install`, `make script-install-apply`, `make setup` | the Cubase script and the guided installation |
| `make clean` | remove `dist/`, caches and coverage files |

The underlying commands:

```sh
uv sync                         # environment
scripts/check.sh                # everything: lint, format, types and tests with coverage
uv run ruff check src tests     # lint
uv run ruff format src tests    # format
uv run mypy                     # types (strict)
uv run pytest                   # tests (integration tests skip themselves)
uv run pytest --cov             # with coverage (fails below 95%)
uv run pytest -m node           # only the Cubase script tests (needs node)
uv build                        # wheel and sdist in dist/
```

## Structure

```text
src/trackwright/
  cli.py            # commands: bridge, serve, setup, doctor, script, ping, config...
  installer.py      # trackwright setup: guided installation with per-step confirmation (TW-1301)
  doctor.py         # diagnostics of the chain (doctor and the last step of setup)
  config.py         # configuration (TOML + environment, pydantic)
  logs.py           # loguru, stderr, interception of logging
  errors.py         # error hierarchy with stable codes
  protocol.py       # "TW" SysEx frames and reassembly
  coremidi.py       # CoreMIDI virtual ports with ctypes (default on macOS; no compiling)
  transport.py      # Transport interface and alternative mido + python-rtmidi transport
  host.py           # script client: correlation, sessions, timeouts
  ops.py            # script operations (reads, writes)
  bridge.py         # daemon with Unix socket, and its client
  hostport.py       # port to Cubase used by the server (BridgeHost)
  fake/             # FakeCubase, the simulator for tests and --simulate: core, editing, automation, writes, reads
  commands.py       # Cubase commands with their observed class
  workspace.py      # the Trackwright/ folder inside a project: layout, safe paths, state.json, profile.toml
  fileio.py         # atomic writes and file locks, shared by the workspace and the analysis cache
  analysis/         # audio analysis (numpy, scipy, soundfile): levels, noise floor, silences, BS.1770 loudness; no Cubase
  jsontypes.py      # JsonObject, the one JSON type alias
  core/             # domain: service (base + mixins), policy, references
    session.py      # CubaseSession: calls to the script, the operation lock, the pinned session, cleanup
    timing.py       # every wait of the service (Timing)
    models/         # tool outputs, one module per group (common, reading, writing, project, podcast, audio)
    tags.py         # Cubase parameter tags by object (Channel, Transport, Slot...)
    timefmt.py      # bars and seconds formats of Cubase's displays
  server.py         # MCP server: the instructions and build_server
  tools/            # the 49 tools, one register() per group (reading, writing, project, podcast_checks,
                    # podcast_plans), with the shared argument types and annotations in common.py
  cubase/           # Trackwright_Bridge.js and installer
tests/
  unit/             # unit tests (simulator, real sockets in /tmp)
  contract/         # in-memory MCP client against the server
  script/           # the real script run with Node.js and an emulated API
  e2e/              # real process over stdio and package build
  integration/      # against real Cubase, opt-in
```

## Test types

| Type | Where | What it demonstrates | When it runs |
|---|---|---|---|
| Unit | `tests/unit` | Each module; the service against `FakeCubase` | Always |
| MCP contract | `tests/contract` | Tools, schemas, annotations and errors as seen by an MCP client | Always |
| Script | `tests/script` | The real ES5 script speaks the same protocol as Python | If `node` is available |
| End-to-end | `tests/e2e` | The executable starts over stdio; the wheel includes the script | Always (`slow`) |
| Integration | `tests/integration` | Behavior with real Cubase | `TRACKWRIGHT_INTEGRATION=1` |
| CoreMIDI | `tests/unit/test_coremidi.py` (marker `coremidi`) | Real virtual ports, visible to the whole system and to Cubase | `TRACKWRIGHT_COREMIDI=1` (set in CI) |

`FakeCubase` reproduces the behaviors verified in the POC. A test that passes against the simulator proves **nothing** about real Cubase: that is what the integration tests are for.

`tests/script/test_conformance.py` keeps the simulator honest: it sends the same operations to the real script (under Node) and to `FakeCubase` and compares the answers by structure, error codes and clamping, for every operation, reads and writes (TW-1719), plus the lists copied between both sides (automation keys, default channel tags, one simulator handler per operation). The Node harness is itself a model of Cubase: a case whose answer depends on what Cubase's API returns where nothing was observed (a plug-in collection out of range) is left out rather than compared. When a test needs Cubase to behave differently, use `fake.override(op, handler)` instead of replacing private methods; an edit-locked parameter is `Param(edit_lock=True)`.

## Integration tests

They need the bridge running and Cubase open with a disposable project.

```sh
TRACKWRIGHT_INTEGRATION=1 uv run pytest tests/integration -v
TRACKWRIGHT_INTEGRATION=1 TRACKWRIGHT_ALLOW_WRITES=1 TRACKWRIGHT_TEST_TRACK="POC-TEST" uv run pytest tests/integration -v
```

Writes are restored at the end. These tests use your real configuration: they do not apply the isolation from `tests/conftest.py`.

## Adding a tool

1. **Issue** in the corresponding epic, with the runtime evidence it relies on.
2. If it needs a new script operation:
   - add it in `cubase/Trackwright_Bridge.js`;
   - add it in `ops.py`;
   - implement it in the `fake/` package (reads in `reads.py`, writes in `writes.py`), with the same result shape; `tests/script/test_conformance.py` compares it with the script;
   - cover it in `tests/script/test_script_node.py`. The test `test_script_ops_match_python_ops` fails if the lists do not match.
3. **Logic** in the appropriate mixin in `core/`: `reading.py`, `writing.py` or `commanding.py`.
   - Writes use `dry_run`, the policy and verification by reading back.
4. **Output model** in the group's module of `core/models/` (exported from `core/models/__init__.py`).
5. **Registration** in the group's module of `tools/`, with a description and annotations (`READ`, `NAVIGATE`, `WRITE` or `DESTRUCTIVE`).
6. **Tests:** service unit tests and contract tests.
7. **Documentation:** a section in `docs/manual/04-tools.md` and the same in its Spanish translation, `docs/manual/04-tools.es.md`. `tests/unit/test_docs.py` fails if it is missing. Every document is written in English (`X.md`) with its Spanish translation (`X.es.md`), updated together.
8. `scripts/check.sh` green and a commit that cites the issue.


## Changing an analysis

Analysis results are cached in each project's `Trackwright/analysis/` under a key that includes the kind's version (`ANALYSIS_VERSIONS` in `analysis/cache.py`, TW-1713). When a change to a module an analysis depends on (`ANALYSIS_SOURCES`) can alter its results, bump that kind's version, so results cached by the old code are never served; then record the new version and the modules' hash in `tests/unit/analysis_versions.json`. `tests/unit/test_cache_versions_tw1713.py` fails until both are done. It cannot tell a comment from an algorithm, so any change to those modules needs the bump (it only costs a recomputation).

Analyses read audio only through `analysis/frames.py` (TW-1715): `iter_blocks` checks every block (read errors and NaN or infinite samples are `BAD_AUDIO`, with the time of the first bad sample) and `iter_frames` cuts the stream into frames whose length is `size / rate` exactly (a 10 ms frame at 22.05 kHz is 9.977 ms). Turn frame indices into seconds with `Frames.time` or `Frames.seconds`, never with the nominal length. Decibels, LUFS and the K-weighting are in `analysis/dsp.py`.

## Mutation testing

`make mutation` runs mutmut 3 (through `uv run --with`, not a project dependency) on the 31 modules listed in `[tool.mutmut]` of `pyproject.toml` (TW-1720: the transport, the policy, the workspace and renders, the Cubase tools and the analysis; kept out: `server.py`, `fake/`, `coremidi.py`, `transport.py`, `cli.py`, `launcher.py`, `installer.py`), through `scripts/mutation.py`. The whole set takes about half an hour on 8 workers; `uv run python scripts/mutation.py run --group <group>` runs one of the five groups, and `--changed origin/main` only the modules a branch changed. The [Mutation workflow](../.github/workflows/mutation.yml) runs the five groups in parallel on demand and when a push to `main` changes the code or the tests (no schedule, to save macOS minutes), and the changed modules on every pull request.

The check fails on a survivor that is not in `tests/mutation_baseline.txt`, or on a module under its floor in `tests/mutation_thresholds.toml`. The floors are a ratchet agreed after the first full run (2026-12-15): each module's rate then, rounded down (from 69 % in `core/final_checking` and `core/writing` to 98 % in `core/timefmt`). The review's targets, 85 % for the safety modules and 75 % for the analysis modules, are the goal, not yet the floor. Mutants tagged `[message]` (an error or note text changed) are left out of the rate. Then:

- `uv run --with mutmut==3.8.1 mutmut show <name>` shows a mutant;
- a survivor that changes behavior needs a test (see `tests/unit/test_mutation_edges.py` and `test_mutation_host.py`); one that only changes a message text, a log argument or something equivalent in Python is recorded as such in the baseline (`[message]`, `[string]`, `[equivalent]`);
- after killing survivors, `uv run python scripts/mutation.py baseline` rewrites the baseline (keeping the reasons already written) and raises the floors; it never lowers one. A change to a mutated function renumbers its mutants, so they show up as new survivors: run `baseline` and review the ones tagged `[unreviewed] new survivor`;
- the 2,388 survivors of the first run are in the baseline by the category their diff falls in, found by a script, not reviewed one by one: 368 `[message]`, 567 `[string]`, 1,453 `[unreviewed]`;
- a survivor that appears only in CI, or only locally, means a test that depends on the machine (clock, load, a case-sensitive disk) or a false kill: replay it with `MUTANT_UNDER_TEST=<name> uv run pytest <tests>` inside `mutants/` before touching the baseline (TW-1724);
- the whole unit suite is selected (mutmut runs only the tests that reach each mutated function); the real CoreMIDI test is deselected, because creating system MIDI ports fails in mutmut's workers (`OSStatus -2`), and the analysis-version guard skips itself, because mutmut rewrites the sources it hashes.

## Releasing a version

1. Update `version` in `pyproject.toml` and the changelog (`CHANGELOG.md` and `CHANGELOG.es.md`); `uv sync` updates `uv.lock`. Update the same version in the Claude Code plugin: `version` in `plugins/claude-code/.claude-plugin/plugin.json` and the `trackwright==` pin in `plugins/claude-code/.mcp.json` (`tests/unit/test_plugin.py` fails otherwise).
2. `make check`, `make mutation` (see the section above) and `claude plugin validate plugins/claude-code --strict` and `claude plugin validate . --strict` (CI cannot run them: it has no `claude` CLI), then commit.
3. Publish (the user does it, with their own token):
   ```sh
   UV_PUBLISH_TOKEN="$(security find-generic-password -a "$USER" -s pypi-token -w)" make publish
   ```
   `make publish-test` does the same against TestPyPI (Keychain entry `testpypi-token`).
4. Tag the published commit (the one `dist/` was built from): `git tag -a vX.Y.Z -m "Trackwright X.Y.Z"`.

A version can never be uploaded twice, even if it is deleted from PyPI.

**Storing the token in the macOS Keychain.** Copy the token from the PyPI page and run:

```sh
security add-generic-password -U -a "$USER" -s pypi-token -w "$(pbpaste)"
pbcopy < /dev/null
```

Do not use the interactive prompt (`-w` with no value): it keeps only 128 characters and PyPI tokens are longer, so the upload fails with `403 Invalid or non-existent authentication information`. After the first release, use a token scoped to the `trackwright` project.

## Changing the Cubase script

- Bump `SCRIPT_VERSION` in the script; the tests check the version.
- Cubase does not reload scripts on its own: install with `uv run trackwright script install --apply` and restart Cubase.
- Validate with the integration tests before considering the change good.
