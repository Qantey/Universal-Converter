"""Exception types for Universal Converter.

Exit codes:
    0  success
    1  conversion not found / invalid input
    2  backend tool not installed
    3  conversion command failed
    4  conversion matrix error
"""

from __future__ import annotations


class UCError(Exception):
    """Base error for Universal Converter."""

    exit_code = 1


class InputNotFound(UCError):
    """The input file does not exist."""

    exit_code = 1


class UnsupportedFile(UCError):
    """The file's format cannot be determined or is not supported."""

    exit_code = 1


class ConversionNotFound(UCError):
    """No conversion is defined for the requested extension pair."""

    exit_code = 1

    def __init__(self, source_ext: str, target_ext: str, suggestions: list[str]) -> None:
        self.source_ext = source_ext
        self.target_ext = target_ext
        self.suggestions = suggestions
        hint = (
            f" Available targets for .{source_ext}: {', '.join(suggestions)}" if suggestions else ""
        )
        super().__init__(f"No conversion from .{source_ext} to .{target_ext}.{hint}")


class BackendUnavailable(UCError):
    """The external tool needed for a conversion is not installed."""

    exit_code = 2

    def __init__(self, backend: str, label: str, install_hint: str) -> None:
        self.backend = backend
        self.label = label
        self.install_hint = install_hint
        super().__init__(f"Backend '{label}' is not available. Install it: {install_hint}")


class ConversionFailed(UCError):
    """The conversion command ran but failed."""

    exit_code = 3

    def __init__(self, command: list[str], returncode: int, stderr_tail: str) -> None:
        self.command = command
        self.returncode = returncode
        self.stderr_tail = stderr_tail
        super().__init__(
            f"Conversion failed (exit code {returncode}): {' '.join(command)}"
            + (f"\n{stderr_tail}" if stderr_tail else "")
        )


class MatrixError(UCError):
    """The conversion matrix file is missing, malformed, or invalid."""

    exit_code = 4
