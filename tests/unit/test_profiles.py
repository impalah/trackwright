"""``profiles``: precedence and the TOML round trip, as properties (TW-1718, item 7)."""

from __future__ import annotations

import tomllib

from hypothesis import given, settings
from hypothesis import strategies as st

from trackwright.profiles import (
    BUILTIN,
    DuckingSettings,
    EditingSettings,
    ShowProfile,
    VoiceSettings,
    profile_toml,
    resolve,
)

maybe_depth = st.none() | st.floats(-60, 0, allow_nan=False)
maybe_padding = st.none() | st.floats(0, 5, allow_nan=False)
names = st.text(st.characters(categories=["L", "N"]), min_size=1, max_size=8)


def layer(depth: float | None, padding: float | None) -> ShowProfile:
    return ShowProfile(ducking=DuckingSettings(depth_db=depth), editing=EditingSettings(padding_seconds=padding))


@given(show_depth=maybe_depth, episode_depth=maybe_depth, show_padding=maybe_padding, episode_padding=maybe_padding,
       with_show=st.booleans(), with_episode=st.booleans())  # fmt: skip
def test_the_highest_layer_that_sets_a_value_wins(
    show_depth: float | None,
    episode_depth: float | None,
    show_padding: float | None,
    episode_padding: float | None,
    with_show: bool,
    with_episode: bool,
) -> None:
    show = layer(show_depth, show_padding) if with_show else None
    episode = layer(episode_depth, episode_padding) if with_episode else None
    resolved, origins, _ = resolve(show, episode)
    layers = [("built-in", BUILTIN.ducking.depth_db, BUILTIN.editing.padding_seconds)]
    if show is not None:
        layers.append(("show", show_depth, show_padding))
    if episode is not None:
        layers.append(("episode", episode_depth, episode_padding))
    for field, path, index in (("depth_db", "ducking.depth_db", 1), ("padding_seconds", "editing.padding_seconds", 2)):
        set_by = [(entry[0], entry[index]) for entry in layers if entry[index] is not None]
        group = resolved.ducking if field == "depth_db" else resolved.editing
        assert getattr(group, field) == (set_by[-1][1] if set_by else None)
        assert origins.get(path) == (set_by[-1][0] if set_by else None)


profiles = st.builds(
    ShowProfile,
    title=st.text(max_size=20),
    notes=st.text(max_size=20),
    ducking=st.builds(DuckingSettings, depth_db=maybe_depth, hold_seconds=st.none() | st.floats(0, 10)),
    editing=st.builds(EditingSettings, padding_seconds=maybe_padding),
    voices=st.dictionaries(names, st.builds(VoiceSettings, pan=st.none() | st.floats(-100, 100)), max_size=3),
)


@given(profile=profiles)
@settings(max_examples=150)
def test_profile_toml_round_trips(profile: ShowProfile) -> None:
    """What ``profile_toml`` writes reads back as the same profile (unset and empty values are left out, and
    read back as unset)."""
    again = ShowProfile.model_validate(tomllib.loads(profile_toml(profile)))
    assert again == profile.model_copy(
        update={"voices": {k: v for k, v in profile.voices.items() if v.pan is not None}}
    )
