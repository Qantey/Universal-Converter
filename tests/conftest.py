"""Shared fixtures for the test suite.

The test matrix uses the real Python interpreter as a "backend" so tests
exercise the full command-building and execution path without mocking
subprocess, while remaining cross-platform.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from uc.matrix import Matrix, load_matrix

COPY_SCRIPT = "import shutil, sys; shutil.copyfile(sys.argv[1], sys.argv[2])"

OUTDIR_SCRIPT = (
    "import os, shutil, sys;"
    "ext, outdir, src = sys.argv[1], sys.argv[2], sys.argv[3];"
    "dst = os.path.join(outdir, os.path.splitext(os.path.basename(src))[0] + '.' + ext);"
    "shutil.copyfile(src, dst)"
)

FAIL_SCRIPT = "import sys; sys.exit(3)"

TEST_MATRIX_DATA: dict[str, object] = {
    "schema": 1,
    "backends": {
        "copy": {"label": "Test copy", "binaries": [sys.executable], "install": "n/a"},
        "copydir": {"label": "Test outdir copy", "binaries": [sys.executable], "install": "n/a"},
        "fail": {"label": "Test fail", "binaries": [sys.executable], "install": "n/a"},
        "strictcopy": {
            "label": "Test strict verify",
            "binaries": [sys.executable],
            "install": "n/a",
            "verify": {"args": ["--version"], "contains": "PYTHON-XYZ-ZZZ-NEVER-MATCHES"},
        },
        "ffstyle": {
            "label": "Test ffmpeg-style",
            "binaries": [sys.executable],
            "install": "n/a",
            "speed_remux": ["--bogus-remux-option"],
            "installer": {
                "windows": "win-installer-cmd",
                "macos": "mac-installer-cmd",
                "linux": "linux-installer-cmd",
            },
        },
        "installable": {
            "label": "Test installable",
            "binaries": [sys.executable],
            "install": "n/a",
            "verify": {"args": ["--version"], "contains": "PYTHON-XYZ-ZZZ-NEVER-MATCHES"},
            "installer": {
                "windows": "python -c pass",
                "macos": "python -c pass",
                "linux": "python -c pass",
            },
        },
    },
    "conversions": [
        {
            "from": "aaa",
            "to": "bbb",
            "backend": "copy",
            "args": ["-c", COPY_SCRIPT, "{input}", "{output}"],
            "lossy": None,
            "note": "copies a file",
        },
        {
            "from": "ccc",
            "to": "ddd",
            "backend": "fail",
            "args": ["-c", FAIL_SCRIPT, "{input}", "{output}"],
            "lossy": None,
            "note": "always fails with exit code 3",
        },
        {
            "from": "eee",
            "to": "fff",
            "backend": "copydir",
            "args": ["-c", OUTDIR_SCRIPT, "{target_ext}", "{outdir}", "{input}"],
            "lossy": None,
            "note": "exercises outdir semantics",
        },
        {
            "from": "ggg",
            "to": "hhh",
            "backend": "strictcopy",
            "args": ["-c", COPY_SCRIPT, "{input}", "{output}"],
            "lossy": None,
            "note": "backend verify never matches python",
        },
        {
            "from": "iii",
            "to": "jjj",
            "backend": "ffstyle",
            "args": ["-c", COPY_SCRIPT, "{input}", "{output}"],
            "lossy": None,
            "note": "speed mode tries the remux template first",
        },
        {
            "from": "mmm",
            "to": "nnn",
            "backend": "copy",
            "args": ["-c", COPY_SCRIPT, "{input}", "{output}"],
            "lossy": True,
            "note": "lossy target for lossless-mode warnings",
        },
        {
            "from": "ooo",
            "to": "ppp",
            "backend": "ffstyle",
            "args": ["-c", "copy", "{input}", "{output}"],
            "lossy": None,
            "note": "already a remux entry; speed mode must not retry",
        },
        {
            "from": "qqq",
            "to": "rrr",
            "backend": "installable",
            "args": ["-c", COPY_SCRIPT, "{input}", "{output}"],
            "lossy": None,
            "note": "backend never verifies; installer is a harmless no-op",
        },
    ],
    "families": {
        "testfam": {
            "backend": "copy",
            "args": ["-c", COPY_SCRIPT, "{input}", "{output}"],
            "extensions": ["aaa"],
        }
    },
}


@pytest.fixture()
def matrix_data() -> dict[str, object]:
    return json.loads(json.dumps(TEST_MATRIX_DATA))


@pytest.fixture()
def matrix_path(tmp_path: Path, matrix_data: dict[str, object]) -> Path:
    path = tmp_path / "matrix.json"
    path.write_text(json.dumps(matrix_data), encoding="utf-8")
    return path


@pytest.fixture()
def matrix(matrix_path: Path) -> Matrix:
    return load_matrix(matrix_path)
