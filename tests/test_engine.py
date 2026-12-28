"""Tests for the conversion engine."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from uc.engine import LOSSLESS, SPEED, Engine
from uc.errors import (
    BackendUnavailable,
    ConversionFailed,
    ConversionNotFound,
    UCError,
    UnsupportedFile,
)
from uc.matrix import Matrix


def _recording_runner(record: list[list[str]], *, fail_option: str | None = None):
    """Fake runner that records commands; optionally fails on a marker option."""

    def runner(command: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
        record.append(list(command))
        if fail_option is not None and fail_option in command:
            return subprocess.CompletedProcess(command, 2, "", "fake failure")
        Path(command[-1]).write_bytes(b"out")
        return subprocess.CompletedProcess(command, 0, "", "")

    return runner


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


def test_unknown_mode_raises(matrix: Matrix, tmp_path: Path) -> None:
    source = tmp_path / "a.aaa"
    source.write_bytes(b"x")
    with pytest.raises(UCError):
        Engine(matrix).convert(source, tmp_path / "a.bbb", mode="turbo")


def test_speed_mode_tries_remux_first_then_fallback(matrix: Matrix, tmp_path: Path) -> None:
    record: list[list[str]] = []
    source = tmp_path / "video.iii"
    source.write_bytes(b"x")
    target = tmp_path / "video.jjj"
    engine = Engine(matrix, runner=_recording_runner(record, fail_option="--bogus-remux-option"))
    result = engine.convert(source, target, mode=SPEED)
    assert result.ok
    assert len(record) == 2
    assert "--bogus-remux-option" in record[0]
    assert "--bogus-remux-option" not in record[1]
    assert result.command == record[1]


def test_speed_mode_skips_remux_when_entry_already_remuxes(matrix: Matrix, tmp_path: Path) -> None:
    record: list[list[str]] = []
    source = tmp_path / "video.ooo"
    source.write_bytes(b"x")
    target = tmp_path / "video.ppp"
    engine = Engine(matrix, runner=_recording_runner(record))
    result = engine.convert(source, target, mode=SPEED)
    assert result.ok
    assert len(record) == 1
    assert "copy" in record[0]


def test_lossless_mode_warns_on_lossy_target(matrix: Matrix, tmp_path: Path) -> None:
    source = tmp_path / "a.mmm"
    source.write_bytes(b"x")
    target = tmp_path / "a.nnn"
    result = Engine(matrix).convert(source, target, mode=LOSSLESS)
    assert result.ok
    assert any("lossy" in w for w in result.warnings)


def test_lossless_mode_no_warning_on_non_lossy(matrix: Matrix, tmp_path: Path) -> None:
    source = tmp_path / "a.aaa"
    source.write_bytes(b"x")
    target = tmp_path / "a.bbb"
    result = Engine(matrix).convert(source, target, mode=LOSSLESS)
    assert result.ok
    assert result.warnings == []


def test_best_effort_uses_family(matrix: Matrix, tmp_path: Path) -> None:
    source = tmp_path / "photo.aaa"
    source.write_bytes(b"payload")
    target = tmp_path / "photo.zzz"
    result = Engine(matrix).best_effort(source, target)
    assert result.ok
    assert result.best_effort
    assert target.read_bytes() == b"payload"
    assert any("Best-effort" in w for w in result.warnings)


def test_best_effort_unknown_family_raises(matrix: Matrix, tmp_path: Path) -> None:
    source = tmp_path / "data.qqq"
    source.write_bytes(b"x")
    with pytest.raises(ConversionNotFound):
        Engine(matrix).best_effort(source, tmp_path / "data.zzz")


def test_convert_allow_best_effort_falls_back(matrix: Matrix, tmp_path: Path) -> None:
    source = tmp_path / "photo.aaa"
    source.write_bytes(b"payload")
    target = tmp_path / "photo.zzz"
    result = Engine(matrix).convert(source, target, allow_best_effort=True)
    assert result.ok
    assert result.best_effort
    assert target.read_bytes() == b"payload"


def test_convert_without_best_effort_raises(matrix: Matrix, tmp_path: Path) -> None:
    source = tmp_path / "photo.aaa"
    source.write_bytes(b"x")
    with pytest.raises(ConversionNotFound):
        Engine(matrix).convert(source, tmp_path / "photo.zzz")


def _patch_native(monkeypatch: pytest.MonkeyPatch, payload: bytes = b"native") -> None:
    monkeypatch.setattr("uc.native.has", lambda source_ext, target_ext: True)

    def fake_convert(source: Path, target: Path, source_ext: str, target_ext: str) -> None:
        target.write_bytes(payload)

    monkeypatch.setattr("uc.native.native_convert", fake_convert)


def test_backend_missing_falls_back_to_native(
    matrix: Matrix, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_native(monkeypatch)
    source = tmp_path / "a.ggg"
    source.write_bytes(b"x")
    target = tmp_path / "a.hhh"
    result = Engine(matrix).convert(source, target)
    assert result.ok
    assert result.native
    assert result.backend == "native"
    assert target.read_bytes() == b"native"
    assert any("not installed" in warning for warning in result.warnings)
    assert any("built-in" in warning.lower() for warning in result.warnings)


def test_allow_native_false_raises_backend_unavailable(
    matrix: Matrix, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_native(monkeypatch)
    source = tmp_path / "a.ggg"
    source.write_bytes(b"x")
    with pytest.raises(BackendUnavailable):
        Engine(matrix).convert(source, tmp_path / "a.hhh", allow_native=False)


def test_matrix_miss_uses_native(
    matrix: Matrix, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_native(monkeypatch)
    source = tmp_path / "a.aaa"
    source.write_bytes(b"x")
    target = tmp_path / "a.zzz"
    result = Engine(matrix).convert(source, target)  # allow_best_effort defaults False
    assert result.ok
    assert result.native
    assert target.read_bytes() == b"native"


def test_best_effort_backend_missing_falls_back_to_native(
    matrix: Matrix, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("uc.backends.shutil.which", lambda *_args, **_kwargs: None)
    _patch_native(monkeypatch)
    source = tmp_path / "a.aaa"
    source.write_bytes(b"x")
    target = tmp_path / "a.zzz"
    result = Engine(matrix).convert(source, target, allow_best_effort=True)
    assert result.ok
    assert result.native
    assert target.read_bytes() == b"native"


def _patch_imaging(monkeypatch: pytest.MonkeyPatch, payload: bytes = b"pillow") -> None:
    monkeypatch.setattr("uc.imaging.has", lambda source_ext, target_ext: True)

    def fake_convert(source: Path, target: Path, source_ext: str, target_ext: str) -> None:
        target.write_bytes(payload)

    monkeypatch.setattr("uc.imaging.imaging_convert", fake_convert)


def test_backend_missing_falls_back_to_pillow(
    matrix: Matrix, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_imaging(monkeypatch)
    source = tmp_path / "a.ggg"
    source.write_bytes(b"x")
    target = tmp_path / "a.hhh"
    result = Engine(matrix).convert(source, target)
    assert result.ok
    assert result.pillow
    assert result.backend == "pillow"
    assert target.read_bytes() == b"pillow"
    assert any("not installed" in warning for warning in result.warnings)
    assert any("Pillow" in warning for warning in result.warnings)


def test_matrix_miss_uses_pillow(
    matrix: Matrix, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_imaging(monkeypatch)
    source = tmp_path / "a.aaa"
    source.write_bytes(b"x")
    target = tmp_path / "a.zzz"
    result = Engine(matrix).convert(source, target)
    assert result.ok
    assert result.pillow
    assert target.read_bytes() == b"pillow"


def test_allow_native_false_skips_pillow(
    matrix: Matrix, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_imaging(monkeypatch)
    source = tmp_path / "a.ggg"
    source.write_bytes(b"x")
    with pytest.raises(BackendUnavailable):
        Engine(matrix).convert(source, tmp_path / "a.hhh", allow_native=False)
