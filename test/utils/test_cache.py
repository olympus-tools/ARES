r"""
________________________________________________________________________
|                                                                      |
|               $$$$$$\  $$$$$$$\  $$$$$$$$\  $$$$$$\                  |
|              $$  __$$\ $$  __$$\ $$  _____|$$  __$$\                 |
|              $$ /  $$ |$$ |  $$ |$$ |      $$ /  \__|                |
|              $$$$$$$$ |$$$$$$$  |$$$$$\    \$$$$$$\                  |
|              $$  __$$ |$$  __$$< $$  __|    \____$$\                 |
|              $$ |  $$ |$$ |  $$ |$$ |      $$\   $$ |                |
|              $$ |  $$ |$$ |  $$ |$$$$$$$$\ \$$$$$$  |                |
|              \__|  \__|\__|  \__|\________| \______/                 |
|                                                                      |
|              Automated Rapid Embedded Simulation (c)                 |
|______________________________________________________________________|

Copyright 2026 olympus-tools contributors. Third-party licenses are
listed in THIRD_PARTY_LICENSES.txt, shipped with every release archive.

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License:

    https://github.com/olympus-tools/ARES/blob/master/LICENSE
"""

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from ares.utils import cache


def _set_os_name(monkeypatch, name: str):
    """Set os.name locally for the cache module."""
    monkeypatch.setattr(
        cache, "os", SimpleNamespace(name=name, environ=os.environ), raising=False
    )


def test_cache_dir_uses_override_and_expands_home(monkeypatch, tmp_path):
    """ARES_CACHE overrides the platform-specific cache directory."""
    monkeypatch.setenv(cache.CACHE_ENV, "~/ares-cache")
    monkeypatch.setenv("HOME", str(tmp_path))

    assert cache.ares_cache_dir() == tmp_path / "ares-cache"


def test_windows_cache_dir_uses_local_app_data(monkeypatch, tmp_path):
    """Windows caches use LOCALAPPDATA when available."""
    monkeypatch.delenv(cache.CACHE_ENV, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    _set_os_name(monkeypatch, "nt")

    assert cache.ares_cache_dir() == tmp_path / "Local" / "ares"


def test_posix_cache_dir_uses_xdg_cache_home(monkeypatch, tmp_path):
    """Linux and macOS use XDG_CACHE_HOME when configured."""
    monkeypatch.delenv(cache.CACHE_ENV, raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg-cache"))
    _set_os_name(monkeypatch, "posix")

    assert cache.ares_cache_dir() == tmp_path / "xdg-cache" / "ares"


def test_posix_cache_dir_falls_back_to_home_cache(monkeypatch, tmp_path):
    """Linux and macOS fall back to ~/.cache when XDG_CACHE_HOME is unset."""
    monkeypatch.delenv(cache.CACHE_ENV, raising=False)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    _set_os_name(monkeypatch, "posix")

    assert cache.ares_cache_dir() == tmp_path / ".cache" / "ares"


def test_cache_dir_error_includes_context_from_error_msg(monkeypatch):
    """The error_msg wrapper adds cache environment-variable context."""
    monkeypatch.delenv(cache.CACHE_ENV, raising=False)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)

    def fail_home():
        raise OSError("home directory unavailable")

    monkeypatch.setattr(Path, "home", fail_home)
    _set_os_name(monkeypatch, "posix")

    with pytest.raises(OSError) as exc_info:
        cache.ares_cache_dir()

    assert "ARES_CACHE, LOCALAPPDATA, or XDG_CACHE_HOME" in str(exc_info.value)
    assert "home directory unavailable" in str(exc_info.value)
