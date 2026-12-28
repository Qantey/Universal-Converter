"""Detection of external conversion tools on the host system.

Tools are located in this order:

1. ``UC_TOOLS_DIR`` environment variable (if set)
2. a ``tools/`` (or ``tools/bin/``) directory next to the app/executable —
   this makes a fully self-contained, offline bundle possible: ship the
   converter binaries there and no system install or internet is needed
3. the system PATH (``shutil.which``)

Each candidate binary is optionally verified by running it and checking
its output (see the ``verify`` block in the matrix JSON).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

WINDOWS = "windows"
MACOS = "macos"
LINUX = "linux"


def current_platform() -> str:
    if sys.platform.startswith("win"):
        return WINDOWS
    if sys.platform == "darwin":
        return MACOS
    return LINUX


def _portable_dirs() -> list[Path]:
    dirs: list[Path] = []
    env = os.environ.get("UC_TOOLS_DIR")
    if env:
        dirs.append(Path(env))
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path.cwd()
    dirs.append(base / "tools")
    dirs.append(base / "tools" / "bin")
    return dirs


@dataclass(frozen=True)
class Backend:
    """An external tool that can perform conversions."""

    name: str
    binaries: tuple[str, ...]
    label: str
    install: str
    verify_args: tuple[str, ...] = ()
    verify_contains: str = ""
    speed_remux: tuple[str, ...] = ()
    installers: dict[str, str] = field(default_factory=dict)

    def _verify(self, binary: str) -> bool:
        """Check the binary identifies itself as the expected tool.

        Guards against name collisions, e.g. Windows' System32 convert.exe
        (NTFS) shadowing ImageMagick's convert.
        """
        if not self.verify_contains:
            return True
        try:
            completed = subprocess.run(
                [binary, *self.verify_args],
                capture_output=True,
                text=True,
                timeout=30,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return self.verify_contains in f"{completed.stdout}\n{completed.stderr}"

    def _find_portable(self, binary: str) -> str | None:
        if Path(binary).is_absolute():
            return None
        for directory in _portable_dirs():
            for candidate in (directory / binary, directory / f"{binary}.exe"):
                if candidate.is_file():
                    return str(candidate)
        return None

    def find_binary(self) -> str | None:
        """Return the path of the first verified binary found."""
        for binary in self.binaries:
            portable = self._find_portable(binary)
            if portable and self._verify(portable):
                return portable
            path = shutil.which(binary)
            if path and self._verify(path):
                return path
        return None

    def is_available(self) -> bool:
        return self.find_binary() is not None

    def install_command(self, platform: str | None = None) -> str | None:
        """The package-manager command that installs this backend, or None."""
        return self.installers.get(platform or current_platform())
