"""Tests for backend detection, portable tools directories, and installers."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from uc.backends import Backend
from uc.matrix import Matrix


def _backend(matrix: Matrix, name: str) -> Backend:
    return matrix.backends[name]


def test_install_command_per_platform(matrix: Matrix) -> None:
    backend = _backend(matrix, "ffstyle")
    assert backend.install_command("windows") == "win-installer-cmd"
    assert backend.install_command("macos") == "mac-installer-cmd"
    assert backend.install_command("linux") == "linux-installer-cmd"
    assert backend.install_command("plan9") is None


def test_install_command_defaults_to_current_platform(matrix: Matrix) -> None:
    backend = _backend(matrix, "ffstyle")
    # Whatever the host platform is, one of the three must resolve.
    assert backend.install_command() in {
        "win-installer-cmd",
        "mac-installer-cmd",
        "linux-installer-cmd",
    }


def test_backend_without_installers(matrix: Matrix) -> None:
    backend = _backend(matrix, "copy")
    assert backend.install_command("windows") is None


def test_speed_remux_parsed(matrix: Matrix) -> None:
    assert _backend(matrix, "ffstyle").speed_remux == ("--bogus-remux-option",)
    assert _backend(matrix, "copy").speed_remux == ()


def test_portable_tools_dir_found_first(tmp_path: Path, monkeypatch) -> None:
    tools = tmp_path / "tools"
    tools.mkdir()
    fake = tools / "fakebin"
    fake.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    monkeypatch.setenv("UC_TOOLS_DIR", str(tools))
    backend = Backend(name="fake", binaries=("fakebin",), label="Fake", install="n/a")
    assert backend.find_binary() == str(fake)


def test_portable_tools_dir_exe_suffix(tmp_path: Path, monkeypatch) -> None:
    tools = tmp_path / "tools"
    tools.mkdir()
    fake = tools / "fakebin.exe"
    fake.write_text("", encoding="utf-8")
    monkeypatch.setenv("UC_TOOLS_DIR", str(tools))
    backend = Backend(name="fake", binaries=("fakebin",), label="Fake", install="n/a")
    assert backend.find_binary() == str(fake)


@pytest.mark.skipif(shutil.which("python") is None, reason="no 'python' on PATH")
def test_portable_dir_miss_falls_through_to_path(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("UC_TOOLS_DIR", str(tmp_path / "empty"))
    # 'python' exists on PATH everywhere; the empty tools dir must not break it.
    backend = Backend(name="py", binaries=("python",), label="Py", install="n/a")
    assert backend.find_binary() is not None


def test_missing_binary_returns_none(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("UC_TOOLS_DIR", str(tmp_path / "empty"))
    backend = Backend(
        name="ghost", binaries=("definitely-not-a-real-binary-xyz",), label="G", install="n/a"
    )
    assert backend.find_binary() is None
