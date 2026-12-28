"""Loading and querying the data-driven conversion matrix.

The matrix is the single source of truth for which conversions exist.
It is stored as JSON (bundled at ``uc/data/conversions.json``) so that
adding or changing conversions usually requires no code changes.
"""

from __future__ import annotations

import importlib.resources
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from uc.backends import Backend
from uc.errors import MatrixError


@dataclass(frozen=True)
class Conversion:
    """A single from->to conversion entry."""

    source_ext: str
    target_ext: str
    backend_name: str
    args: tuple[str, ...]
    lossy: bool | None
    note: str


@dataclass(frozen=True)
class Family:
    """A group of related formats shareable via a generic best-effort command."""

    name: str
    backend_name: str
    args: tuple[str, ...]
    extensions: frozenset[str]


def normalize_ext(value: str) -> str:
    """Strip leading dots and lowercase an extension."""
    return value.lstrip(".").strip().lower()


@dataclass
class Matrix:
    """The parsed conversion matrix."""

    schema: int
    backends: dict[str, Backend]
    conversions: dict[tuple[str, str], Conversion]
    families: dict[str, Family] = field(default_factory=dict)
    ext_owner: dict[str, str] = field(default_factory=dict)

    def find(self, source_ext: str, target_ext: str) -> Conversion | None:
        return self.conversions.get((normalize_ext(source_ext), normalize_ext(target_ext)))

    def targets_for(self, source_ext: str) -> list[str]:
        key = normalize_ext(source_ext)
        return sorted(to for (src, to) in self.conversions if src == key)

    def sources_for(self, target_ext: str) -> list[str]:
        key = normalize_ext(target_ext)
        return sorted(src for (src, to) in self.conversions if to == key)

    def all_conversions(self) -> list[Conversion]:
        return [self.conversions[key] for key in sorted(self.conversions)]

    def family_for_extension(self, ext: str) -> Family | None:
        name = self.ext_owner.get(normalize_ext(ext))
        return self.families.get(name) if name else None


def _parse_backend(name: str, data: Any) -> Backend:
    if not isinstance(data, dict):
        raise MatrixError(f"backend '{name}' must be an object")
    binaries = data.get("binaries")
    if (
        not isinstance(binaries, list)
        or not binaries
        or not all(isinstance(item, str) and item for item in binaries)
    ):
        raise MatrixError(f"backend '{name}' needs a non-empty 'binaries' list")
    verify_args: tuple[str, ...] = ()
    verify_contains = ""
    verify = data.get("verify")
    if verify is not None:
        if not isinstance(verify, dict):
            raise MatrixError(f"backend '{name}' 'verify' must be an object")
        raw_args = verify.get("args", [])
        contains = verify.get("contains", "")
        if not isinstance(raw_args, list) or not all(isinstance(item, str) for item in raw_args):
            raise MatrixError(f"backend '{name}' verify 'args' must be a list of strings")
        if not isinstance(contains, str) or not contains:
            raise MatrixError(f"backend '{name}' verify needs a non-empty 'contains' string")
        verify_args = tuple(raw_args)
        verify_contains = contains
    speed_remux_data = data.get("speed_remux", [])
    if not isinstance(speed_remux_data, list) or not all(
        isinstance(item, str) for item in speed_remux_data
    ):
        raise MatrixError(f"backend '{name}' 'speed_remux' must be a list of strings")
    installers: dict[str, str] = {}
    installer_data = data.get("installer", {})
    if installer_data:
        if not isinstance(installer_data, dict):
            raise MatrixError(f"backend '{name}' 'installer' must be an object")
        for platform, command in installer_data.items():
            if not isinstance(platform, str) or not isinstance(command, str) or not command:
                raise MatrixError(f"backend '{name}' installer entries must be non-empty strings")
            installers[platform] = command
    return Backend(
        name=name,
        binaries=tuple(binaries),
        label=str(data.get("label", name)),
        install=str(data.get("install", "")),
        verify_args=verify_args,
        verify_contains=verify_contains,
        speed_remux=tuple(speed_remux_data),
        installers=installers,
    )


def _parse_conversion(data: Any, backends: dict[str, Backend]) -> Conversion:
    if not isinstance(data, dict):
        raise MatrixError(f"conversion entry must be an object, got {type(data).__name__}")
    source = data.get("from")
    target = data.get("to")
    backend_name = data.get("backend")
    args = data.get("args")
    if not isinstance(source, str) or not isinstance(target, str):
        raise MatrixError("conversion entry needs 'from' and 'to' string fields")
    if not isinstance(backend_name, str) or backend_name not in backends:
        raise MatrixError(
            f"conversion {source}->{target} references unknown backend '{backend_name}'"
        )
    if not isinstance(args, list) or not all(isinstance(item, str) for item in args):
        raise MatrixError(f"conversion {source}->{target} needs an 'args' list of strings")
    lossy = data.get("lossy")
    if lossy is not None and not isinstance(lossy, bool):
        raise MatrixError(f"conversion {source}->{target} 'lossy' must be true/false/null")
    return Conversion(
        source_ext=normalize_ext(source),
        target_ext=normalize_ext(target),
        backend_name=backend_name,
        args=tuple(args),
        lossy=lossy,
        note=str(data.get("note", "")),
    )


def _build_matrix(data: Any, *, origin: str) -> Matrix:
    if not isinstance(data, dict):
        raise MatrixError(f"{origin}: top level must be an object")
    raw_backends = data.get("backends")
    raw_conversions = data.get("conversions")
    if not isinstance(raw_backends, dict) or not isinstance(raw_conversions, list):
        raise MatrixError(f"{origin}: needs 'backends' object and 'conversions' list")
    schema = data.get("schema", 1)
    if not isinstance(schema, int):
        raise MatrixError(f"{origin}: 'schema' must be an integer")
    backends = {
        str(name): _parse_backend(str(name), payload) for name, payload in raw_backends.items()
    }
    families = _parse_families(data.get("families", {}), backends, origin=origin)
    ext_owner: dict[str, str] = {}
    for family_name, family in families.items():
        for ext in family.extensions:
            if ext in ext_owner:
                raise MatrixError(
                    f"{origin}: extension '{ext}' belongs to both families "
                    f"'{ext_owner[ext]}' and '{family_name}'"
                )
            ext_owner[ext] = family_name
    conversions: dict[tuple[str, str], Conversion] = {}
    for entry in raw_conversions:
        conversion = _parse_conversion(entry, backends)
        key = (conversion.source_ext, conversion.target_ext)
        if key in conversions:
            raise MatrixError(f"{origin}: duplicate conversion {key[0]}->{key[1]}")
        conversions[key] = conversion
    return Matrix(
        schema=schema,
        backends=backends,
        conversions=conversions,
        families=families,
        ext_owner=ext_owner,
    )


def _parse_families(data: Any, backends: dict[str, Backend], *, origin: str) -> dict[str, Family]:
    if not data:
        return {}
    if not isinstance(data, dict):
        raise MatrixError(f"{origin}: 'families' must be an object")
    families: dict[str, Family] = {}
    for name, payload in data.items():
        if not isinstance(payload, dict):
            raise MatrixError(f"{origin}: family '{name}' must be an object")
        backend_name = payload.get("backend")
        args = payload.get("args")
        extensions = payload.get("extensions")
        if not isinstance(backend_name, str) or backend_name not in backends:
            raise MatrixError(f"{origin}: family '{name}' references unknown backend")
        if not isinstance(args, list) or not all(isinstance(item, str) for item in args):
            raise MatrixError(f"{origin}: family '{name}' needs an 'args' list of strings")
        if (
            not isinstance(extensions, list)
            or not extensions
            or not all(isinstance(item, str) and item for item in extensions)
        ):
            raise MatrixError(f"{origin}: family '{name}' needs a non-empty 'extensions' list")
        families[str(name)] = Family(
            name=str(name),
            backend_name=backend_name,
            args=tuple(args),
            extensions=frozenset(normalize_ext(item) for item in extensions),
        )
    return families


def load_matrix(path: Path) -> Matrix:
    """Load a matrix from an explicit JSON file path."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MatrixError(f"cannot read matrix file '{path}': {exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise MatrixError(f"matrix file '{path}' is not valid JSON: {exc}") from exc
    return _build_matrix(data, origin=str(path))


def _bundled_matrix_text() -> str:
    """Read the bundled conversions.json, with a PyInstaller (_MEIPASS) fallback."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / "uc" / "data" / "conversions.json"
        if candidate.is_file():
            return candidate.read_text(encoding="utf-8")
    return (
        importlib.resources.files("uc")
        .joinpath("data")
        .joinpath("conversions.json")
        .read_text(encoding="utf-8")
    )


def load_default_matrix() -> Matrix:
    """Load the matrix bundled with the package."""
    try:
        text = _bundled_matrix_text()
    except OSError as exc:
        raise MatrixError(f"cannot read bundled matrix: {exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise MatrixError(f"bundled matrix is not valid JSON: {exc}") from exc
    return _build_matrix(data, origin="bundled matrix")
