"""``renders``: names that are safe and never reuse an existing render, as properties (TW-1718, item 7)."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from trackwright.renders import MAX_NAME, PROVENANCE_SUFFIX, SUFFIX, next_name, slug


@given(st.text(max_size=100))
def test_a_slug_is_safe_short_and_never_empty(text: str) -> None:
    name = slug(text)
    assert re.fullmatch(r"[A-Za-z0-9._-]+", name)
    assert len(name) <= MAX_NAME
    assert not name.startswith((".", "-"))
    assert slug(name) == name  # stable


@given(base=st.text(max_size=20), taken=st.sets(st.integers(1, 6), max_size=6), with_json=st.booleans())
def test_next_name_is_always_free(base: str, taken: set[int], with_json: bool) -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        safe = slug(base)
        for number in taken:
            stem = safe if number == 1 else f"{safe}-{number}"
            (root / f"{stem}{PROVENANCE_SUFFIX if with_json else SUFFIX}").write_text("x")
        name = next_name(root, base)
        assert name.endswith(SUFFIX)
        assert not (root / name).exists()
        assert not (root / name).with_suffix(PROVENANCE_SUFFIX).exists()
        first_free = min(n for n in range(1, 8) if n not in taken)
        assert name == (f"{safe}{SUFFIX}" if first_free == 1 else f"{safe}-{first_free}{SUFFIX}")
