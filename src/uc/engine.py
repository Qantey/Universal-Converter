"""Orchestration of conversions using external tools.

The engine resolves a (source, target) extension pair against the matrix,
finds the backend binary, builds the command from the JSON argument
template, and runs it. Placeholders supported in ``args`` templates:

    {input}       absolute-ish path of the source file
    {output}      path of the target file
    {outdir}      directory of the target file
    {target_ext}  target extension without the dot

Backends whose template contains ``{outdir}`` (e.g. LibreOffice) write
``<outdir>/<input stem>.<target_ext>``; the engine moves that file to the
requested target path when the stems differ.
"""

from __future__ import annotations

import shutil
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from uc.errors import (
    BackendUnavailable,
    ConversionFailed,
    ConversionNotFound,
    UnsupportedFile,
)
from uc.matrix import Matrix

Runner = Callable[[list[str], int], "subprocess.CompletedProcess[str]"]

DEFAULT_TIMEOUT_SECONDS = 600


def run_command(command: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
    """Default runner: execute a command and capture its output."""
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout)


@dataclass
class ConversionResult:
    """Outcome of a single conversion."""

    ok: bool
    input: Path
    output: Path
    source_ext: str
    target_ext: str
    backend: str
    command: list[str] | None = None
    duration_ms: int | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "input": str(self.input),
            "output": str(self.output),
            "from": self.source_ext,
            "to": self.target_ext,
            "backend": self.backend,
            "command": self.command,
            "duration_ms": self.duration_ms,
            "error": self.error,
        }


def _tail(text: str | None, limit: int = 2000) -> str:
    if not text:
        return ""
    stripped = text.strip()
    return stripped if len(stripped) <= limit else stripped[-limit:]


class Engine:
    """Converts files according to the matrix."""

    def __init__(
        self,
        matrix: Matrix,
        runner: Runner | None = None,
        timeout: int = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self.matrix = matrix
        self.runner: Runner = runner if runner is not None else run_command
        self.timeout = timeout

    def convert(self, source: Path, target: Path, *, dry_run: bool = False) -> ConversionResult:
        source_ext = source.suffix.lstrip(".").lower()
        target_ext = target.suffix.lstrip(".").lower()
        if not source_ext:
            raise UnsupportedFile(f"Cannot determine source format: '{source}' has no extension")
        if not target_ext:
            raise UnsupportedFile(f"Cannot determine target format: '{target}' has no extension")

        conversion = self.matrix.find(source_ext, target_ext)
        if conversion is None:
            raise ConversionNotFound(source_ext, target_ext, self.matrix.targets_for(source_ext))

        backend = self.matrix.backends[conversion.backend_name]
        binary = backend.find_binary()
        if binary is None:
            if dry_run:
                binary = backend.binaries[0]
            else:
                raise BackendUnavailable(backend.name, backend.label, backend.install)

        uses_outdir = any("{outdir}" in arg for arg in conversion.args)
        args = [
            arg.replace("{input}", str(source))
            .replace("{output}", str(target))
            .replace("{outdir}", str(target.parent))
            .replace("{target_ext}", target_ext)
            for arg in conversion.args
        ]
        command = [binary, *args]

        if dry_run:
            return ConversionResult(
                ok=True,
                input=source,
                output=target,
                source_ext=source_ext,
                target_ext=target_ext,
                backend=backend.name,
                command=command,
            )

        target.parent.mkdir(parents=True, exist_ok=True)
        start = time.monotonic()
        try:
            completed = self.runner(command, self.timeout)
        except subprocess.TimeoutExpired:
            raise ConversionFailed(
                command, -1, f"command timed out after {self.timeout} seconds"
            ) from None
        duration_ms = int((time.monotonic() - start) * 1000)

        if completed.returncode != 0:
            raise ConversionFailed(command, completed.returncode, _tail(completed.stderr))

        if uses_outdir:
            produced = target.parent / f"{source.stem}.{target_ext}"
            if not produced.exists():
                raise ConversionFailed(
                    command, completed.returncode, "tool reported success but produced no output"
                )
            if produced != target:
                shutil.move(str(produced), str(target))
        elif not target.exists():
            raise ConversionFailed(
                command, completed.returncode, "tool reported success but produced no output"
            )

        return ConversionResult(
            ok=True,
            input=source,
            output=target,
            source_ext=source_ext,
            target_ext=target_ext,
            backend=backend.name,
            command=command,
            duration_ms=duration_ms,
        )
