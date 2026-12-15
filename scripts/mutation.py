"""Mutation testing (TW-1720): run mutmut on the modules of ``[tool.mutmut]`` and check the result.

    uv run python scripts/mutation.py run                   # every module (``make mutation``)
    uv run python scripts/mutation.py run --group core-tools # one group (the nightly CI matrix)
    uv run python scripts/mutation.py run --changed origin/main  # only the modules a branch changed (PRs)
    uv run python scripts/mutation.py check                 # check the results already in ``mutants/``
    uv run python scripts/mutation.py baseline              # record the current survivors and rates

The check fails on a survivor that is not in the baseline (``tests/mutation_baseline.txt``: a mutant name and
its category) or on a module whose kill rate is under its threshold (``tests/mutation_thresholds.toml``).

The thresholds are a ratchet, agreed after the first full run (2026-12-15): each module's is its rate then,
rounded down, so the job fails when a change lets a module slip, and a module is raised by writing tests and
running ``baseline`` again, which never lowers a threshold. The review's targets (85 % for the safety
modules, 75 % for the analysis modules) are the goal, not yet the floor. Mutants tagged ``[message]`` (an
error text replaced) are left out of the rate; every other survivor counts against it, and a mutant no test
reaches counts as a survivor. Standard library only; mutmut itself runs through ``uv run --with``.
"""

# ruff: noqa: T201, S603, S607  (a command-line report that runs git and mutmut)
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MUTMUT = ["uv", "run", "--with", "mutmut==3.8.1", "mutmut"]
BASELINE = ROOT / "tests" / "mutation_baseline.txt"
THRESHOLDS = ROOT / "tests" / "mutation_thresholds.toml"
TARGETS = {"safety": 85.0, "analysis": 75.0}
KILLED = {1, 3, 36, 37, -24, 24, 152, 255}  # killed, or detected as a timeout or a type error
SURVIVED = {0, 5, 33}  # survived, or reached by no test
SKIPPED = {34, None}
GROUPS = {  # the nightly matrix: about a quarter of an hour each on three workers
    "ipc": ["protocol", "core.policy", "core.refs", "ops", "host", "hostport", "core.timefmt"],
    "files": ["workspace", "fileio", "renders", "profiles", "library", "analysis.cache"],
    "core-edits": ["core.importing", "core.analyzing", "core.ranges", "core.writing", "core.base", "core.session"],
    "core-tools": ["core.exporting", "core.rendering", "core.previewing", "core.render_specs", "core.final_checking"],
    "analysis": ["analysis.qc", "analysis.delivery", "analysis.detect", "analysis.leveling", "analysis.ducking",
                 "analysis.speech", "analysis.loudness"],
}  # fmt: skip


def source_paths() -> list[str]:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return list(config["tool"]["mutmut"]["source_paths"])


def module_of(path: str) -> str:
    """``src/trackwright/core/final_checking.py`` -> ``trackwright.core.final_checking``."""
    return path.removeprefix("src/").removesuffix(".py").replace("/", ".")


def group_modules(group: str) -> list[str]:
    return [f"trackwright.{name}" for name in GROUPS[group]]


def target(module: str) -> float:
    return TARGETS["analysis" if module.startswith("trackwright.analysis.") else "safety"]


def thresholds() -> dict[str, float]:
    if not THRESHOLDS.exists():
        return {}
    return {k: float(v) for k, v in tomllib.loads(THRESHOLDS.read_text(encoding="utf-8")).items()}


def threshold(module: str, floors: dict[str, float]) -> float:
    """The module's ratchet, or the review's target for a module not measured yet."""
    return floors.get(module, target(module))


@dataclass
class Baseline:
    accepted: dict[str, str] = field(default_factory=dict)
    """Mutant name -> its category and why it survives (``[message] ...`` for a replaced error text)."""

    @classmethod
    def load(cls) -> Baseline:
        accepted = {}
        if BASELINE.exists():
            for line in BASELINE.read_text(encoding="utf-8").splitlines():
                name, _, why = line.partition("#")
                if name.strip():
                    accepted[name.strip()] = why.strip()
        return cls(accepted)

    def message_only(self, name: str) -> bool:
        return self.accepted.get(name, "").startswith("[message]")


def results() -> dict[str, dict[str, int | None]]:
    """Exit code of every mutant, by module, from mutmut's ``.meta`` files."""
    found: dict[str, dict[str, int | None]] = {}
    for path in source_paths():
        meta = ROOT / "mutants" / f"{path}.meta"
        if meta.exists():
            codes = json.loads(meta.read_text(encoding="utf-8")).get("exit_code_by_key", {})
            found[module_of(path)] = codes
    return found


@dataclass
class ModuleResult:
    module: str
    counts: Counter[str]
    rate: float | None
    new: list[str]
    threshold: float

    @property
    def passed(self) -> bool:
        return not self.new and (self.rate is None or self.rate >= self.threshold)


def evaluate(codes: dict[str, int | None], module: str, baseline: Baseline, floor: float) -> ModuleResult:
    counts: Counter[str] = Counter()
    new = []
    for name, code in sorted(codes.items()):
        if code in SKIPPED:
            counts["skipped"] += 1
        elif code in KILLED:
            counts["killed"] += 1
        elif baseline.message_only(name):
            counts["message"] += 1
        else:
            counts["survived" if code in SURVIVED else "suspicious"] += 1
            if name not in baseline.accepted:
                new.append(name)
    checked = counts["killed"] + counts["survived"] + counts["suspicious"]
    rate = 100.0 * counts["killed"] / checked if checked else None
    return ModuleResult(module, counts, rate, new, floor)


def evaluated(modules: list[str] | None) -> list[ModuleResult] | None:
    found = results()
    if not found or all(code is None for codes in found.values() for code in codes.values()):
        print("mutmut checked no mutant: see its output above (a failing test stops it)", file=sys.stderr)
        return None
    baseline, floors = Baseline.load(), thresholds()
    return [
        evaluate(codes, module, baseline, threshold(module, floors))
        for module, codes in found.items()
        if (modules is None or module in modules) and any(code is not None for code in codes.values())
    ]


def check(modules: list[str] | None = None) -> int:
    measured = evaluated(modules)
    if measured is None:
        return 2
    print(f"{'module':36} {'killed':>7} {'surv.':>6} {'msg':>4} {'rate':>7} {'min':>5} {'goal':>5}")
    for result in measured:
        rate = "-" if result.rate is None else f"{result.rate:.1f}%"
        survived = result.counts["survived"] + result.counts["suspicious"]
        print(f"{result.module:36} {result.counts['killed']:>7} {survived:>6} {result.counts['message']:>4} "
              f"{rate:>7} {result.threshold:>5.0f} {target(result.module):>5.0f}"
              f"{'' if result.passed else '  FAIL'}")  # fmt: skip
        for name in result.new:
            print(f"    new survivor: {name}")
    return 0 if all(r.passed for r in measured) else 1


def changed_modules(base: str) -> list[str]:
    diff = subprocess.run(["git", "diff", "--name-only", f"{base}...HEAD"], cwd=ROOT, check=True,
                          capture_output=True, text=True).stdout.split()  # fmt: skip
    return [module_of(p) for p in source_paths() if p in diff]


def run(modules: list[str] | None, children: int) -> int:
    if modules == []:
        print("no mutated module changed")
        return 0
    patterns = [f"{m}.*" for m in modules] if modules else []
    subprocess.run([*MUTMUT, "run", "--max-children", str(children), *patterns], cwd=ROOT, check=True)
    return check(modules)


def write_baseline() -> int:
    """The current survivors (reasons already written are kept; new ones are tagged to review) and the ratchet:
    each measured module's rate rounded down, never below the threshold it had."""
    baseline, floors = Baseline.load(), thresholds()
    measured = evaluated(None)
    if measured is None:
        return 2
    lines = []
    checked = {r.module for r in measured}
    for module, codes in results().items():
        if module not in checked:  # not run this time (a group or a branch): its entries stay as they were
            continue
        for name, code in sorted(codes.items()):
            if code not in SKIPPED and code not in KILLED:
                lines.append(f"{name}  # {baseline.accepted.get(name) or '[unreviewed] new survivor'}")
    lines += [f"{name}  # {why}" for name, why in baseline.accepted.items()
              if not any(name.startswith(f"{module}.") for module in checked)]  # fmt: skip
    lines.sort()
    BASELINE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    for result in measured:
        if result.rate is not None:
            floors[result.module] = max(floors.get(result.module, 0.0), math.floor(result.rate))
    text = "".join(f'"{module}" = {floors[module]:g}\n' for module in sorted(floors))
    THRESHOLDS.write_text("# Kill-rate floors (TW-1720): see scripts/mutation.py; only ever raised.\n" + text,
                          encoding="utf-8")  # fmt: skip
    print(f"{len(lines)} survivors in {BASELINE.relative_to(ROOT)}; {len(floors)} thresholds")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    run_parser = sub.add_parser("run")
    which = run_parser.add_mutually_exclusive_group()
    which.add_argument("--changed", metavar="BASE", help="only the modules changed since BASE")
    which.add_argument("--group", choices=sorted(GROUPS), help="one group of modules")
    run_parser.add_argument("--max-children", type=int, default=4)
    sub.add_parser("check")
    sub.add_parser("baseline")
    args = parser.parse_args()
    if args.command == "run":
        modules = changed_modules(args.changed) if args.changed else group_modules(args.group) if args.group else None
        return run(modules, args.max_children)
    if args.command == "check":
        return check()
    return write_baseline()


if __name__ == "__main__":
    sys.exit(main())
