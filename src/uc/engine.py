"""Orchestration of conversions using external tools.

The engine resolves a (source, target) extension pair against the matrix,
finds the backend binary, builds the command from the JSON argument
template, and runs it. Placeholders supported in ``args`` templates:

    {input}       path of the source file
    {output}      path of the target file
    {outdir}      directory of the target file
    {target_ext}  target extension without the dot

Backends whose template contains ``{outdir}`` (e.g. LibreOffice) write
``<outdir>/<input stem>.<target_ext>``; the engine moves that file to the
requested target path when the stems differ.

Conversion modes:

    speed      prefer the fastest path: for backends with a ``speed_remux``
               template (FFmpeg), try a stream copy first and fall back to
               the matrix command when the codecs are not copy-compatible
    lossless   avoid lossy targets where possible; lossy targets produce a
               warning (they are never silently converted)

Pairs missing from the matrix can still be attempted via
:meth:`Engine.best_effort`, which uses the format "family" generic command
(e.g. ImageMagick handles nearly any image-to-image conversion).
"""

from __future__ import annotations

import shutil
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from uc import imaging, native
from uc.errors import (
    BackendUnavailable,
    ConversionFailed,
    ConversionNotFound,
    UCError,
    UnsupportedFile,
)
from uc.imaging import IMAGING_WARNING
from uc.matrix import Matrix
from uc.native import NATIVE_WARNING

Runner = Callable[[list[str], int], "subprocess.CompletedProcess[str]"]

DEFAULT_TIMEOUT_SECONDS = 600
SPEED = "speed"
LOSSLESS = "lossless"
MODES = (SPEED, LOSSLESS)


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
    mode: str = SPEED
    best_effort: bool = False
    native: bool = False
    pillow: bool = False
    command: list[str] | None = None
    duration_ms: int | None = None
    error: str | None = None
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "input": str(self.input),
            "output": str(self.output),
            "from": self.source_ext,
            "to": self.target_ext,
            "backend": self.backend,
            "mode": self.mode,
            "best_effort": self.best_effort,
            "native": self.native,
            "pillow": self.pillow,
            "command": self.command,
            "duration_ms": self.duration_ms,
            "error": self.error,
            "warnings": self.warnings,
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

    # -- helpers ----------------------------------------------------------------

    @staticmethod
    def _substitute(
        template: tuple[str, ...] | list[str], source: Path, target: Path, target_ext: str
    ) -> list[str]:
        return [
            arg.replace("{input}", str(source))
            .replace("{output}", str(target))
            .replace("{outdir}", str(target.parent))
            .replace("{target_ext}", target_ext)
            for arg in template
        ]

    def _extensions(self, source: Path, target: Path) -> tuple[str, str]:
        source_ext = source.suffix.lstrip(".").lower()
        target_ext = target.suffix.lstrip(".").lower()
        if not source_ext:
            raise UnsupportedFile(f"Cannot determine source format: '{source}' has no extension")
        if not target_ext:
            raise UnsupportedFile(f"Cannot determine target format: '{target}' has no extension")
        return source_ext, target_ext

    def _attempt(
        self, command: list[str], source: Path, target: Path, target_ext: str, uses_outdir: bool
    ) -> tuple[bool, int, str | None]:
        """Run one command; return (success, returncode, error)."""
        try:
            completed = self.runner(command, self.timeout)
        except subprocess.TimeoutExpired:
            return False, -1, f"command timed out after {self.timeout} seconds"
        if completed.returncode != 0:
            return False, completed.returncode, _tail(completed.stderr) or None
        if uses_outdir:
            produced = target.parent / f"{source.stem}.{target_ext}"
            if not produced.exists():
                return False, completed.returncode, "tool reported success but produced no output"
            if produced != target:
                shutil.move(str(produced), str(target))
        elif not target.exists():
            return False, completed.returncode, "tool reported success but produced no output"
        return True, completed.returncode, None

    @staticmethod
    def _warnings(
        mode: str, lossy: bool | None, best_effort: bool, source_ext: str, target_ext: str
    ) -> list[str]:
        warnings: list[str] = []
        if mode == LOSSLESS and lossy:
            warnings.append(
                f"Target format .{target_ext} is lossy while 'lossless' focus was selected."
            )
        if best_effort:
            warnings.append(
                f"Best-effort conversion .{source_ext} -> .{target_ext}: no predefined "
                "conversion exists; results may be imperfect."
            )
        return warnings

    # -- public API ---------------------------------------------------------------

    def convert(
        self,
        source: Path,
        target: Path,
        *,
        mode: str = SPEED,
        dry_run: bool = False,
        allow_best_effort: bool = False,
        allow_native: bool = True,
    ) -> ConversionResult:
        if mode not in MODES:
            raise UCError(f"Unknown mode '{mode}'. Expected one of: {', '.join(MODES)}")
        source_ext, target_ext = self._extensions(source, target)

        conversion = self.matrix.find(source_ext, target_ext)
        if conversion is None:
            if not dry_run:
                if allow_best_effort:
                    try:
                        return self.best_effort(source, target, mode=mode)
                    except BackendUnavailable:
                        note = (
                            f"No predefined .{source_ext} -> .{target_ext} conversion "
                            "and the format family backend is not installed."
                        )
                        if allow_native and imaging.has(source_ext, target_ext):
                            return self._imaging_convert(
                                source, target, source_ext, target_ext, mode, note=note
                            )
                        if allow_native and native.has(source_ext, target_ext):
                            return self._native_convert(
                                source, target, source_ext, target_ext, mode, note=note
                            )
                        raise
                if allow_native and imaging.has(source_ext, target_ext):
                    return self._imaging_convert(
                        source,
                        target,
                        source_ext,
                        target_ext,
                        mode,
                        note=f"No predefined .{source_ext} -> .{target_ext} conversion.",
                    )
                if allow_native and native.has(source_ext, target_ext):
                    return self._native_convert(
                        source,
                        target,
                        source_ext,
                        target_ext,
                        mode,
                        note=f"No predefined .{source_ext} -> .{target_ext} conversion.",
                    )
            raise ConversionNotFound(source_ext, target_ext, self.matrix.targets_for(source_ext))

        backend = self.matrix.backends[conversion.backend_name]
        binary = backend.find_binary()
        if binary is None:
            if dry_run:
                binary = backend.binaries[0]
            else:
                note = (
                    f"{backend.label} is not installed, so the dedicated "
                    f".{source_ext} -> .{target_ext} conversion is unavailable."
                )
                if allow_native and imaging.has(source_ext, target_ext):
                    return self._imaging_convert(
                        source, target, source_ext, target_ext, mode, note=note
                    )
                if allow_native and native.has(source_ext, target_ext):
                    return self._native_convert(
                        source, target, source_ext, target_ext, mode, note=note
                    )
                raise BackendUnavailable(backend.name, backend.label, backend.install)

        main_args = self._substitute(conversion.args, source, target, target_ext)
        uses_outdir = any("{outdir}" in arg for arg in conversion.args)
        attempts: list[tuple[list[str], bool]] = [([binary, *main_args], uses_outdir)]

        already_remux = "-c" in conversion.args and "copy" in conversion.args
        if mode == SPEED and backend.speed_remux and not already_remux and not uses_outdir:
            remux_args = self._substitute(backend.speed_remux, source, target, target_ext)
            attempts.insert(0, ([binary, *remux_args], False))

        if dry_run:
            return ConversionResult(
                ok=True,
                input=source,
                output=target,
                source_ext=source_ext,
                target_ext=target_ext,
                backend=backend.name,
                mode=mode,
                command=attempts[-1][0],
            )

        target.parent.mkdir(parents=True, exist_ok=True)
        start = time.monotonic()
        last_command = attempts[-1][0]
        last_returncode = -1
        last_error: str | None = None
        for command, attempt_outdir in attempts:
            last_command = command
            ok, returncode, error = self._attempt(
                command, source, target, target_ext, attempt_outdir
            )
            last_returncode = returncode
            last_error = error
            if ok:
                duration_ms = int((time.monotonic() - start) * 1000)
                return ConversionResult(
                    ok=True,
                    input=source,
                    output=target,
                    source_ext=source_ext,
                    target_ext=target_ext,
                    backend=backend.name,
                    mode=mode,
                    command=command,
                    duration_ms=duration_ms,
                    warnings=self._warnings(mode, conversion.lossy, False, source_ext, target_ext),
                )
        raise ConversionFailed(last_command, last_returncode, last_error or "")

    def _native_convert(
        self,
        source: Path,
        target: Path,
        source_ext: str,
        target_ext: str,
        mode: str,
        *,
        note: str,
    ) -> ConversionResult:
        """Run a built-in fallback conversion (no external tools)."""
        target.parent.mkdir(parents=True, exist_ok=True)
        start = time.monotonic()
        native.native_convert(source, target, source_ext, target_ext)
        duration_ms = int((time.monotonic() - start) * 1000)
        return ConversionResult(
            ok=True,
            input=source,
            output=target,
            source_ext=source_ext,
            target_ext=target_ext,
            backend="native",
            mode=mode,
            native=True,
            duration_ms=duration_ms,
            warnings=[note, NATIVE_WARNING],
        )

    def _imaging_convert(
        self,
        source: Path,
        target: Path,
        source_ext: str,
        target_ext: str,
        mode: str,
        *,
        note: str,
    ) -> ConversionResult:
        """Run a built-in Pillow image fallback (no external tools)."""
        target.parent.mkdir(parents=True, exist_ok=True)
        start = time.monotonic()
        imaging.imaging_convert(source, target, source_ext, target_ext)
        duration_ms = int((time.monotonic() - start) * 1000)
        return ConversionResult(
            ok=True,
            input=source,
            output=target,
            source_ext=source_ext,
            target_ext=target_ext,
            backend="pillow",
            mode=mode,
            pillow=True,
            duration_ms=duration_ms,
            warnings=[note, IMAGING_WARNING],
        )

    def best_effort(self, source: Path, target: Path, *, mode: str = SPEED) -> ConversionResult:
        """Attempt a conversion with no matrix entry, via the source format family."""
        if mode not in MODES:
            raise UCError(f"Unknown mode '{mode}'. Expected one of: {', '.join(MODES)}")
        source_ext, target_ext = self._extensions(source, target)

        family = self.matrix.family_for_extension(source_ext)
        if family is None:
            raise ConversionNotFound(
                source_ext,
                target_ext,
                self.matrix.targets_for(source_ext),
            )

        backend = self.matrix.backends[family.backend_name]
        binary = backend.find_binary()
        if binary is None:
            raise BackendUnavailable(backend.name, backend.label, backend.install)

        args = self._substitute(family.args, source, target, target_ext)
        command = [binary, *args]
        target.parent.mkdir(parents=True, exist_ok=True)
        start = time.monotonic()
        ok, returncode, error = self._attempt(command, source, target, target_ext, False)
        if not ok:
            raise ConversionFailed(command, returncode, error or "")
        duration_ms = int((time.monotonic() - start) * 1000)
        return ConversionResult(
            ok=True,
            input=source,
            output=target,
            source_ext=source_ext,
            target_ext=target_ext,
            backend=backend.name,
            mode=mode,
            best_effort=True,
            command=command,
            duration_ms=duration_ms,
            warnings=self._warnings(mode, None, True, source_ext, target_ext),
        )
