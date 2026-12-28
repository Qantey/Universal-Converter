"""Detection of external conversion tools on the host system."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class Backend:
    """An external tool that can perform conversions."""

    name: str
    binaries: tuple[str, ...]
    label: str
    install: str
    verify_args: tuple[str, ...] = ()
    verify_contains: str = ""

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

    def find_binary(self) -> str | None:
        """Return the path of the first verified binary found on PATH."""
        for binary in self.binaries:
            path = shutil.which(binary)
            if path and self._verify(path):
                return path
        return None

    def is_available(self) -> bool:
        return self.find_binary() is not None
