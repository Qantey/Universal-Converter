"""Tests for the command-line interface."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from uc import __version__
from uc.cli import main
from uc.engine import ConversionResult, Engine
from uc.errors import BackendUnavailable


class _FakeStdin:
    def __init__(self, is_tty: bool) -> None:
        self._is_tty = is_tty

    def isatty(self) -> bool:
        return self._is_tty


def _install_result(source: Path, target: Path) -> ConversionResult:
    return ConversionResult(
        ok=True,
        input=source,
        output=target,
        source_ext="qqq",
        target_ext="rrr",
        backend="installable",
    )


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["version"]) == 0
    assert __version__ in capsys.readouterr().out


def test_list_json(matrix_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["list", "--matrix", str(matrix_path), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["count"] == 8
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


def test_convert_install_yes_retries(
    matrix_path: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "in.qqq"
    source.write_bytes(b"x")
    target = tmp_path / "out" / "t.rrr"
    calls = {"n": 0}
    installed = {"ran": False}

    def fake_convert(self: Engine, src: Path, dst: Path, **kwargs: object) -> ConversionResult:
        calls["n"] += 1
        if calls["n"] == 1:
            raise BackendUnavailable("installable", "Test installable", "n/a")
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(b"done")
        return _install_result(src, dst)

    def fake_install(*args: object, **kwargs: object) -> int:
        installed["ran"] = True
        return 0

    monkeypatch.setattr(Engine, "convert", fake_convert)
    monkeypatch.setattr("uc.cli._run_installer", fake_install)

    code = main(["convert", "--matrix", str(matrix_path), "--json", "-y", str(source), str(target)])
    assert code == 0
    assert installed["ran"] is True
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert target.read_bytes() == b"done"


def test_convert_install_prompt_declined(
    matrix_path: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "stdin", _FakeStdin(True))
    monkeypatch.setattr("builtins.input", lambda: "n")
    installed = {"ran": False}

    def fake_install(*args: object, **kwargs: object) -> int:
        installed["ran"] = True
        return 0

    monkeypatch.setattr("uc.cli._run_installer", fake_install)
    source = tmp_path / "in.qqq"
    source.write_bytes(b"x")
    code = main(
        ["convert", "--matrix", str(matrix_path), "--json", str(source), str(tmp_path / "t.rrr")]
    )
    assert code == 2
    assert installed["ran"] is False
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["type"] == "BackendUnavailable"


def test_convert_install_prompt_accepts(
    matrix_path: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "stdin", _FakeStdin(True))
    monkeypatch.setattr("builtins.input", lambda: "y")
    calls = {"n": 0}

    def fake_convert(self: Engine, src: Path, dst: Path, **kwargs: object) -> ConversionResult:
        calls["n"] += 1
        if calls["n"] == 1:
            raise BackendUnavailable("installable", "Test installable", "n/a")
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(b"done")
        return _install_result(src, dst)

    def fake_install(*args: object, **kwargs: object) -> int:
        return 0

    monkeypatch.setattr(Engine, "convert", fake_convert)
    monkeypatch.setattr("uc.cli._run_installer", fake_install)
    source = tmp_path / "in.qqq"
    source.write_bytes(b"x")
    target = tmp_path / "out" / "t.rrr"
    code = main(["convert", "--matrix", str(matrix_path), "--json", str(source), str(target)])
    assert code == 0
    assert calls["n"] == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert target.read_bytes() == b"done"


def test_convert_no_install_flag(
    matrix_path: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    installed = {"ran": False}

    def fake_install(*args: object, **kwargs: object) -> int:
        installed["ran"] = True
        return 0

    monkeypatch.setattr("uc.cli._run_installer", fake_install)
    source = tmp_path / "in.qqq"
    source.write_bytes(b"x")
    code = main(
        [
            "convert",
            "--matrix",
            str(matrix_path),
            "--no-install",
            "--json",
            str(source),
            str(tmp_path / "t.rrr"),
        ]
    )
    assert code == 2
    assert installed["ran"] is False
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False


def test_convert_install_retry_still_missing(
    matrix_path: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_convert(self: Engine, src: Path, dst: Path, **kwargs: object) -> ConversionResult:
        raise BackendUnavailable("installable", "Test installable", "n/a")

    def fake_install(*args: object, **kwargs: object) -> int:
        return 0

    monkeypatch.setattr(Engine, "convert", fake_convert)
    monkeypatch.setattr("uc.cli._run_installer", fake_install)
    source = tmp_path / "in.qqq"
    source.write_bytes(b"x")
    code = main(
        [
            "convert",
            "--matrix",
            str(matrix_path),
            "--json",
            "-y",
            str(source),
            str(tmp_path / "t.rrr"),
        ]
    )
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert "still cannot see it" in str(payload["error"])


def test_convert_missing_backend_noninteractive_note(
    matrix_path: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "stdin", _FakeStdin(False))
    source = tmp_path / "in.qqq"
    source.write_bytes(b"x")
    code = main(["convert", "--matrix", str(matrix_path), str(source), str(tmp_path / "t.rrr")])
    assert code == 2
    err = capsys.readouterr().err
    assert "--yes" in err
    assert "Test installable" in err


def test_convert_native_fallback_cli(
    matrix_path: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("uc.native.has", lambda source_ext, target_ext: True)

    def fake_convert(source: Path, target: Path, source_ext: str, target_ext: str) -> None:
        target.write_bytes(b"native")

    monkeypatch.setattr("uc.native.native_convert", fake_convert)
    source = tmp_path / "in.ggg"
    source.write_bytes(b"x")
    target = tmp_path / "out" / "t.hhh"
    code = main(["convert", "--matrix", str(matrix_path), "--json", str(source), str(target)])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["native"] is True
    assert payload["backend"] == "native"


def test_convert_no_native_cli(
    matrix_path: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Even with native coverage available, --no-native must fail hard.
    monkeypatch.setattr("uc.native.has", lambda source_ext, target_ext: True)
    source = tmp_path / "in.ggg"
    source.write_bytes(b"x")
    code = main(
        [
            "convert",
            "--matrix",
            str(matrix_path),
            "--no-native",
            "--json",
            str(source),
            str(tmp_path / "out" / "t.hhh"),
        ]
    )
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False


def test_convert_pillow_fallback_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # No --matrix: uses the bundled matrix. ImageMagick is forced missing, so
    # a real jpg -> png conversion routes to the built-in Pillow layer.
    from PIL import Image

    monkeypatch.setattr("uc.backends.shutil.which", lambda *_a, **_k: None)
    source = tmp_path / "p.jpg"
    Image.new("RGB", (8, 8), (10, 200, 30)).save(source)
    target = tmp_path / "p.png"
    code = main(["convert", "--json", str(source), str(target)])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["pillow"] is True
    assert payload["backend"] == "pillow"


def test_no_subcommand_launches_gui(monkeypatch: pytest.MonkeyPatch) -> None:
    # Double-clicking the exe (no subcommand) must route to the GUI rather
    # than erroring with a usage message.
    monkeypatch.setattr("uc.cli.cmd_gui", lambda args, runner: 7)
    assert main([]) == 7


def test_parse_no_args_defaults_to_gui_func() -> None:
    from uc.cli import build_parser, cmd_gui

    args = build_parser().parse_args([])
    assert args.command is None
    assert args.func is cmd_gui


def test_parse_subcommand_still_sets_its_func() -> None:
    from uc.cli import build_parser, cmd_version

    args = build_parser().parse_args(["version"])
    assert args.command == "version"
    assert args.func is cmd_version
