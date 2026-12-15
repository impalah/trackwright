from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from trackwright.config import Settings, default_socket_dir, load_settings
from trackwright.config import user_temp_dir as real_user_temp_dir
from trackwright.errors import ConfigError


def test_defaults_are_read_only(tmp_path: Path) -> None:
    settings = load_settings(environ={})
    assert settings.writes.enabled is False
    assert settings.writes.allowed_tracks == ()
    assert settings.source is None
    assert settings.bridge.to_cubase_port == "Trackwright To Cubase"
    assert settings.bridge.socket_path.name == "bridge.sock"


def test_default_socket_dir_uses_tmpdir_and_uid(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    assert default_socket_dir() == tmp_path / f"trackwright-{os.getuid()}"  # conftest: tests follow $TMPDIR


@pytest.mark.skipif(sys.platform != "darwin", reason="the macOS per-user temporary folder")
def test_on_macos_the_socket_folder_does_not_depend_on_tmpdir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """TW-1722 (I-07): the same folder with $TMPDIR, with another $TMPDIR and without it."""
    seen = set()
    for value in (str(tmp_path), None):
        if value is None:
            monkeypatch.delenv("TMPDIR", raising=False)
        else:
            monkeypatch.setenv("TMPDIR", value)
        seen.add(real_user_temp_dir())  # imported before the conftest replaces it
    assert len(seen) == 1
    (folder,) = seen
    assert folder != tmp_path
    assert folder.is_dir()


def test_load_from_file(tmp_path: Path) -> None:
    cfg = tmp_path / "config.toml"
    cfg.write_text(
        """
[bridge]
request_timeout = 2.5
socket_dir = "~/sockets"

[writes]
enabled = true
allowed_tracks = ["POC-TEST"]

[logging]
level = "debug"
file = "~/logs/tw.log"
""",
        encoding="utf-8",
    )
    settings = load_settings(cfg)
    assert settings.source == cfg
    assert settings.bridge.request_timeout == 2.5
    assert settings.writes.enabled is True
    assert settings.writes.allowed_tracks == ("POC-TEST",)
    assert settings.logging.level == "DEBUG"
    assert settings.bridge.socket_dir == Path("~/sockets").expanduser()
    assert settings.logging.file == Path("~/logs/tw.log").expanduser()


def test_env_variable_points_to_file(tmp_path: Path) -> None:
    cfg = tmp_path / "x.toml"
    cfg.write_text("[writes]\nenabled = true\n", encoding="utf-8")
    assert load_settings(environ={"TRACKWRIGHT_CONFIG": str(cfg)}).writes.enabled is True


def test_explicit_missing_file_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_settings(tmp_path / "missing.toml")


def test_default_location_is_used_when_present() -> None:
    default = Path("~/.config/trackwright/config.toml").expanduser()
    default.parent.mkdir(parents=True)
    default.write_text("[logging]\nlevel = 'WARNING'\n", encoding="utf-8")
    assert load_settings(environ={}).logging.level == "WARNING"


@pytest.mark.parametrize(
    "content",
    [
        "[bridge]\nrequest_timeout = 99\n",
        "[bridge]\nunknown = 1\n",
        "[surprise]\nx = 1\n",
        "[logging]\nlevel = 'LOUD'\n",
        "source = '/etc/passwd'\n",
        "not toml = = =",
    ],
)
def test_invalid_files_are_rejected(tmp_path: Path, content: str) -> None:
    cfg = tmp_path / "bad.toml"
    cfg.write_text(content, encoding="utf-8")
    with pytest.raises(ConfigError) as caught:
        load_settings(cfg)
    assert caught.value.code == "CONFIG_ERROR"


def test_settings_are_immutable() -> None:
    settings = Settings()
    with pytest.raises(ValueError, match="frozen"):
        settings.writes.enabled = True


def test_default_paths_are_expanded_and_absolute() -> None:
    """Regression (TW-1014): defaults are not validated by pydantic unless asked, so '~' stayed literal."""
    settings = Settings()
    assert settings.script.install_dir.is_absolute()
    assert "~" not in str(settings.script.install_dir)
    assert (
        settings.script.install_dir
        == Path("~/Documents/Steinberg/Cubase/MIDI Remote/Driver Scripts/Local/trackwright/bridge").expanduser()
    )
    assert settings.bridge.socket_dir.is_absolute()


def test_missing_explicit_file_can_be_allowed(tmp_path: Path) -> None:
    missing = tmp_path / "new.toml"
    with pytest.raises(ConfigError) as caught:
        load_settings(missing, environ={})
    assert caught.value.code == "CONFIG_ERROR"
    assert load_settings(missing, environ={}, missing_ok=True).source is None
