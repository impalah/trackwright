"""TW-1720: the mutation set, its CI groups and its ratchet stay consistent."""

from __future__ import annotations

import importlib.util
import sys
import tomllib
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]


def mutation() -> ModuleType:
    spec = importlib.util.spec_from_file_location("mutation_script", ROOT / "scripts" / "mutation.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_the_groups_cover_every_mutated_module_once() -> None:
    script = mutation()
    grouped = [m for group in script.GROUPS for m in script.group_modules(group)]
    assert sorted(grouped) == sorted(script.module_of(p) for p in script.source_paths())
    assert len(grouped) == len(set(grouped))
    workflow = (ROOT / ".github" / "workflows" / "mutation.yml").read_text(encoding="utf-8")
    assert f"group: [{', '.join(script.GROUPS)}]" in workflow


def test_every_threshold_is_a_mutated_module_and_a_percentage() -> None:
    script = mutation()
    floors = tomllib.loads((ROOT / "tests" / "mutation_thresholds.toml").read_text(encoding="utf-8"))
    modules = {script.module_of(p) for p in script.source_paths()}
    assert set(floors) <= modules
    assert all(0 < value <= 100 for value in floors.values())


def test_every_baseline_entry_has_a_category() -> None:
    lines = (ROOT / "tests" / "mutation_baseline.txt").read_text(encoding="utf-8").splitlines()
    assert lines
    for line in lines:
        name, _, why = line.partition("#")
        assert name.strip().startswith("trackwright."), line
        assert why.strip().split(" ", 1)[0] in {"[message]", "[string]", "[unreviewed]", "[equivalent]"}, line


def test_a_baseline_never_lowers_a_floor(tmp_path: Path, monkeypatch: object) -> None:
    script = mutation()
    result = script.evaluate(
        {"a": 1, "b": 0, "c": 0, "d": None}, "trackwright.renders", script.Baseline({"b": "[message] x"}), 50.0
    )
    assert result.counts["killed"] == 1
    assert result.counts["message"] == 1
    assert result.new == ["c"]
    assert result.rate == 50.0
    assert not result.passed  # a new survivor fails even above the floor
    assert script.threshold("trackwright.analysis.speech", {}) == 75.0
    assert script.threshold("trackwright.core.final_checking", {}) == 85.0
    assert script.threshold("trackwright.core.final_checking", {"trackwright.core.final_checking": 69.0}) == 69.0
