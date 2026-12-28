"""Machine-readable capabilities dump for agents and scripts.

A single JSON document describing everything an autonomous client needs
to use the converter: version, modes, exit codes, backend availability
(with install commands), format families, and the full conversion
matrix. Available via ``uc capabilities`` and the MCP ``capabilities``
tool.
"""

from __future__ import annotations

from typing import Any

from uc import __version__, imaging, native
from uc.engine import MODES
from uc.matrix import Matrix

EXIT_CODES: dict[str, str] = {
    "0": "success",
    "1": "conversion not found / invalid input",
    "2": "backend tool not installed",
    "3": "conversion command failed",
    "4": "conversion matrix error",
}

PLACEHOLDERS = ["{input}", "{output}", "{outdir}", "{target_ext}"]


def backend_status(matrix: Matrix) -> dict[str, Any]:
    """Per-backend availability, detected binary, and install command."""
    status: dict[str, Any] = {}
    for name, backend in sorted(matrix.backends.items()):
        binary = backend.find_binary()
        status[name] = {
            "label": backend.label,
            "available": binary is not None,
            "binary": binary,
            "install_command": backend.install_command(),
            "install_hint": backend.install,
        }
    return status


def build_capabilities(matrix: Matrix) -> dict[str, Any]:
    """Build the full capabilities document."""
    return {
        "app": "universal-converter",
        "version": __version__,
        "matrix_schema": matrix.schema,
        "modes": list(MODES),
        "default_mode": "speed",
        "exit_codes": EXIT_CODES,
        "placeholders": PLACEHOLDERS,
        "backends": backend_status(matrix),
        "native": {
            "pairs": [list(pair) for pair in native.native_pairs()],
            "note": (
                "Built-in zero-dependency fallback conversions; used "
                "automatically (with a warning) when the dedicated backend "
                "is missing or a pair is not in the matrix."
            ),
        },
        "imaging": {
            "engine": "Pillow",
            "extensions": imaging.supported_extensions(),
            "note": (
                "Built-in image fallbacks via Pillow (a core dependency); used "
                "automatically when ImageMagick is missing or a pair is not in "
                "the matrix. Covers raster formats (jpg/png/gif/webp/tiff/bmp/"
                "ico/tga/ppm); svg/pdf/avif/heic/jp2 still need ImageMagick."
            ),
        },
        "families": {
            name: {
                "backend": family.backend_name,
                "extensions": sorted(family.extensions),
            }
            for name, family in sorted(matrix.families.items())
        },
        "conversions": [
            {
                "from": c.source_ext,
                "to": c.target_ext,
                "backend": c.backend_name,
                "lossy": c.lossy,
                "note": c.note,
            }
            for c in matrix.all_conversions()
        ],
    }
