"""Tests for matrix loading, validation, and querying."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from uc.errors import MatrixError
from uc.matrix import load_default_matrix, load_matrix


def test_default_matrix_loads() -> None:
    matrix = load_default_matrix()
    assert matrix.backends
    assert matrix.conversions
    assert matrix.find("jpg", "png") is not None
    assert matrix.find("mp4", "mkv") is not None


def test_default_matrix_entries_well_formed() -> None:
    matrix = load_default_matrix()
    for (src, dst), conversion in matrix.conversions.items():
        assert src == src.lstrip(".").lower()
        assert dst == dst.lstrip(".").lower()
        assert conversion.backend_name in matrix.backends
        assert conversion.args


def test_find_is_case_and_dot_insensitive(matrix) -> None:
    assert matrix.find(".AAA", "Bbb") is not None


def test_targets_for(matrix) -> None:
    assert matrix.targets_for("aaa") == ["bbb"]


def test_sources_for(matrix) -> None:
    assert matrix.sources_for("bbb") == ["aaa"]


def test_backend_verify_fields_parsed(matrix) -> None:
    strict = matrix.backends["strictcopy"]
    assert strict.verify_contains == "PYTHON-XYZ-ZZZ-NEVER-MATCHES"
    assert strict.verify_args == ("--version",)
    assert matrix.backends["copy"].verify_contains == ""


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(MatrixError):
        load_matrix(tmp_path / "nope.json")


def test_invalid_json_raises(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(MatrixError):
        load_matrix(path)


def test_unknown_backend_raises(tmp_path: Path) -> None:
    data = {
        "schema": 1,
        "backends": {},
        "conversions": [
            {"from": "a", "to": "b", "backend": "ghost", "args": [], "lossy": None, "note": ""}
        ],
    }
    path = tmp_path / "m.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(MatrixError):
        load_matrix(path)


def test_duplicate_pair_raises(tmp_path: Path) -> None:
    entry = {"from": "a", "to": "b", "backend": "copy", "args": [], "lossy": None, "note": ""}
    data = {"schema": 1, "backends": {"copy": {"binaries": ["x"]}}, "conversions": [entry, entry]}
    path = tmp_path / "m.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(MatrixError):
        load_matrix(path)
