"""Tests for the machine-readable capabilities document."""

from __future__ import annotations

from uc.capabilities import EXIT_CODES, build_capabilities
from uc.matrix import Matrix, load_default_matrix


def test_default_capabilities_shape() -> None:
    payload = build_capabilities(load_default_matrix())
    assert payload["app"] == "universal-converter"
    assert payload["modes"] == ["speed", "lossless"]
    assert payload["default_mode"] == "speed"
    assert set(payload["exit_codes"]) == set(EXIT_CODES)
    assert payload["backends"]
    assert payload["families"]
    assert payload["conversions"]


def test_backend_status_fields() -> None:
    payload = build_capabilities(load_default_matrix())
    for status in payload["backends"].values():
        assert isinstance(status["available"], bool)
        assert "label" in status
        assert "install_command" in status


def test_test_matrix_capabilities(matrix: Matrix) -> None:
    payload = build_capabilities(matrix)
    assert "ffstyle" in payload["backends"]
    assert payload["families"]["testfam"]["extensions"] == ["aaa"]
    pairs = {(c["from"], c["to"]) for c in payload["conversions"]}
    assert ("aaa", "bbb") in pairs


def test_cli_capabilities_json(matrix_path, capsys) -> None:
    from uc.cli import main

    assert main(["capabilities", "--matrix", str(matrix_path)]) == 0
    import json

    payload = json.loads(capsys.readouterr().out)
    assert payload["app"] == "universal-converter"


def test_imaging_section() -> None:
    from uc import imaging

    payload = build_capabilities(load_default_matrix())
    assert payload["imaging"]["engine"] == "Pillow"
    assert payload["imaging"]["extensions"] == imaging.supported_extensions()
    assert {"jpg", "png", "webp"} <= set(payload["imaging"]["extensions"])
