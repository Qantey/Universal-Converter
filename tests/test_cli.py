"""Tests for the command-line interface."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from uc import __version__
from uc.cli import main


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["version"]) == 0
    assert __version__ in capsys.readouterr().out


def test_list_json(matrix_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["list", "--matrix", str(matrix_path), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["count"] == 7
    pairs = {(c["from"], c["to"]) for c in payload["conversions"]}
    assert ("aaa", "bbb") in pairs


def test_list_filters(matrix_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["list", "--matrix", str(matrix_path), "--from", "aaa", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["count"] == 1
    assert payload["conversions"][0]["to"] == "bbb"


def test_tools_json(matrix_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["tools", "--matrix", str(matrix_path), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["backends"]["copy"]["available"] is True


def test_convert_json_success(
    matrix_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "in.aaa"
    source.write_bytes(b"data")
    target = tmp_path / "out" / "target.bbb"
    code = main(["convert", "--matrix", str(matrix_path), "--json", str(source), str(target)])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert target.read_bytes() == b"data"


def test_convert_failure_json(
    matrix_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "in.ccc"
    source.write_bytes(b"data")
    target = tmp_path / "out" / "target.ddd"
    code = main(["convert", "--matrix", str(matrix_path), "--json", str(source), str(target)])
    assert code == 3
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False


def test_convert_not_found_json(
    matrix_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "in.aaa"
    source.write_bytes(b"x")
    code = main(
        ["convert", "--matrix", str(matrix_path), "--json", str(source), str(tmp_path / "out.zzz")]
    )
    assert code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False


def test_convert_missing_input(
    matrix_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "convert",
            "--matrix",
            str(matrix_path),
            str(tmp_path / "missing.aaa"),
            str(tmp_path / "x.bbb"),
        ]
    )
    assert code == 1
    assert "not found" in capsys.readouterr().err


def test_convert_dry_run(
    matrix_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "in.aaa"
    source.write_bytes(b"x")
    target = tmp_path / "out" / "target.bbb"
    code = main(["convert", "--matrix", str(matrix_path), "--dry-run", str(source), str(target)])
    assert code == 0
    out = capsys.readouterr().out
    assert out.startswith("Would run:")
    assert not target.exists()


def test_convert_lossless_warns_on_lossy(
    matrix_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "in.mmm"
    source.write_bytes(b"x")
    target = tmp_path / "out" / "target.nnn"
    code = main(
        [
            "convert",
            "--matrix",
            str(matrix_path),
            "--mode",
            "lossless",
            "--json",
            str(source),
            str(target),
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["warnings"]


def test_convert_best_effort_cli(
    matrix_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "in.aaa"
    source.write_bytes(b"data")
    target = tmp_path / "out" / "target.zzz"
    code = main(
        [
            "convert",
            "--matrix",
            str(matrix_path),
            "--best-effort",
            "--json",
            str(source),
            str(target),
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["best_effort"] is True
    assert target.read_bytes() == b"data"


def test_install_unknown_backend(matrix_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["install", "--matrix", str(matrix_path), "nosuchbackend"])
    assert code == 1
    assert "Unknown backend" in capsys.readouterr().err
