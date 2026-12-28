"""Tests for the conversion engine."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from uc.engine import Engine
from uc.errors import (
    BackendUnavailable,
    ConversionFailed,
    ConversionNotFound,
    UnsupportedFile,
)
from uc.matrix import Matrix


def test_convert_end_to_end(matrix: Matrix, tmp_path: Path) -> None:
    source = tmp_path / "photo.aaa"
    source.write_bytes(b"payload")
    target = tmp_path / "out" / "photo.bbb"
    result = Engine(matrix).convert(source, target)
    assert result.ok
    assert target.read_bytes() == b"payload"
    assert result.duration_ms is not None
    assert result.command is not None


def test_not_found_raises_with_suggestions(matrix: Matrix, tmp_path: Path) -> None:
    source = tmp_path / "a.aaa"
    source.write_bytes(b"x")
    with pytest.raises(ConversionNotFound) as exc_info:
        Engine(matrix).convert(source, tmp_path / "a.zzz")
    assert "bbb" in exc_info.value.suggestions


def test_missing_source_extension_raises(matrix: Matrix, tmp_path: Path) -> None:
    source = tmp_path / "noext"
    source.write_bytes(b"x")
    with pytest.raises(UnsupportedFile):
        Engine(matrix).convert(source, tmp_path / "out.bbb")


def test_missing_target_extension_raises(matrix: Matrix, tmp_path: Path) -> None:
    source = tmp_path / "a.aaa"
    source.write_bytes(b"x")
    with pytest.raises(UnsupportedFile):
        Engine(matrix).convert(source, tmp_path / "out")


def test_backend_unavailable_raises(matrix: Matrix, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("uc.backends.shutil.which", lambda *_args, **_kwargs: None)
    source = tmp_path / "a.aaa"
    source.write_bytes(b"x")
    with pytest.raises(BackendUnavailable):
        Engine(matrix).convert(source, tmp_path / "a.bbb")


def test_backend_verify_rejects_wrong_binary(matrix: Matrix, tmp_path: Path) -> None:
    # The strictcopy backend verifies its binary prints a string Python never
    # prints, so detection must fail even though the binary exists.
    source = tmp_path / "a.ggg"
    source.write_bytes(b"x")
    with pytest.raises(BackendUnavailable):
        Engine(matrix).convert(source, tmp_path / "a.hhh")


def test_failure_surfaces_returncode(matrix: Matrix, tmp_path: Path) -> None:
    source = tmp_path / "a.ccc"
    source.write_bytes(b"x")
    with pytest.raises(ConversionFailed) as exc_info:
        Engine(matrix).convert(source, tmp_path / "a.ddd")
    assert exc_info.value.returncode == 3


def test_dry_run_does_not_execute(matrix: Matrix, tmp_path: Path) -> None:
    source = tmp_path / "a.aaa"
    source.write_bytes(b"x")
    target = tmp_path / "a.bbb"
    result = Engine(matrix).convert(source, target, dry_run=True)
    assert result.command is not None
    assert str(source) in result.command
    assert not target.exists()


def test_outdir_semantics_renames_output(matrix: Matrix, tmp_path: Path) -> None:
    source = tmp_path / "slide.eee"
    source.write_bytes(b"deck")
    target = tmp_path / "out" / "renamed.fff"
    result = Engine(matrix).convert(source, target)
    assert result.ok
    assert target.read_bytes() == b"deck"
    assert not (tmp_path / "out" / "slide.fff").exists()


def test_timeout_maps_to_failure(matrix: Matrix, tmp_path: Path) -> None:
    def raiser(command: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(command, timeout)

    source = tmp_path / "a.ccc"
    source.write_bytes(b"x")
    engine = Engine(matrix, runner=raiser)
    with pytest.raises(ConversionFailed):
        engine.convert(source, tmp_path / "a.ddd")
