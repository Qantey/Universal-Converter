"""Command-line interface for Universal Converter."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import TextIO

from uc import __version__
from uc.backends import Backend
from uc.capabilities import build_capabilities
from uc.engine import MODES, ConversionResult, Engine, Runner
from uc.errors import BackendUnavailable, InputNotFound, UCError
from uc.matrix import Matrix, load_default_matrix, load_matrix, normalize_ext

_LOSSY_LABELS = {True: "yes", False: "no", None: "~"}


def _load_matrix(args: argparse.Namespace) -> Matrix:
    path = getattr(args, "matrix", None) or os.environ.get("UC_MATRIX")
    if path:
        return load_matrix(Path(path))
    return load_default_matrix()


def _print_warnings(result: ConversionResult) -> None:
    for warning in result.warnings:
        print(f"warning: {warning}")


def _run_installer(backend: Backend, stream: TextIO = sys.stdout) -> int | None:
    """Run the backend's package-manager installer.

    Returns the installer's exit code, or None when no installer is defined
    for this platform.
    """
    command = backend.install_command()
    if command is None:
        return None
    print(f"Running: {command}", file=stream)
    print("(installing a backend requires an internet connection)", file=stream)
    completed = subprocess.run(shlex.split(command))
    if completed.returncode != 0:
        print(
            f"error: installer exited with code {completed.returncode}. "
            f"On Linux you may need sudo: {command}",
            file=sys.stderr,
        )
        return completed.returncode
    print(f"Installed {backend.label}. Verify with: uc tools", file=stream)
    return 0


def _confirm_install(args: argparse.Namespace, backend: Backend) -> bool:
    if args.yes:
        return True
    if not sys.stdin.isatty():
        print(
            f"note: rerun with --yes (or run 'uc install {backend.name}') to "
            f"install {backend.label} automatically.",
            file=sys.stderr,
        )
        return False
    print(
        f"Install {backend.label} now? This requires an internet connection. [y/N] ",
        file=sys.stderr,
    )
    try:
        answer = input()
    except (EOFError, KeyboardInterrupt):
        return False
    return answer.strip().lower() in ("y", "yes")


def cmd_convert(args: argparse.Namespace, runner: Runner | None) -> int:
    engine = Engine(_load_matrix(args), runner=runner)
    source = Path(args.input)
    target = Path(args.output)
    if not source.exists():
        raise InputNotFound(f"input file not found: {source}")

    def convert() -> ConversionResult:
        return engine.convert(
            source,
            target,
            mode=args.mode,
            dry_run=args.dry_run,
            allow_best_effort=args.best_effort,
            allow_native=not args.no_native,
        )

    try:
        result = convert()
    except BackendUnavailable as exc:
        backend = engine.matrix.backends.get(exc.backend)
        if (
            backend is None
            or backend.install_command() is None
            or args.no_install
            or not _confirm_install(args, backend)
        ):
            raise
        if _run_installer(backend, sys.stderr) != 0:
            raise
        try:
            result = convert()
        except BackendUnavailable:
            message = (
                f"{backend.label} was installed but this process still cannot see it "
                "(a PATH update needs a new terminal). Rerun uc convert, or place "
                "the tool's binaries in a tools/ folder next to uc."
            )
            if args.json:
                print(
                    json.dumps(
                        {"ok": False, "error": message, "type": "BackendUnavailable"},
                        ensure_ascii=False,
                    )
                )
            else:
                print(f"error: {message}", file=sys.stderr)
            return 2

    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False))
    elif args.dry_run:
        print("Would run:", " ".join(result.command or []))
        _print_warnings(result)
    else:
        print(
            f"Converted {source} -> {target} "
            f"({result.source_ext} -> {result.target_ext} "
            f"via {result.backend}, mode {result.mode}, {result.duration_ms} ms)"
        )
        _print_warnings(result)
    return 0


def cmd_install(args: argparse.Namespace, runner: Runner | None) -> int:
    matrix = _load_matrix(args)
    name = normalize_ext(args.backend).replace(".", "")
    backend = matrix.backends.get(name)
    if backend is None:
        known = ", ".join(sorted(matrix.backends))
        raise UCError(f"Unknown backend '{args.backend}'. Known backends: {known}")
    rc = _run_installer(backend)
    if rc is None:
        raise UCError(
            f"No installer defined for backend '{backend.label}' on this platform. "
            f"Install it manually: {backend.install}"
        )
    return rc


def cmd_gui(args: argparse.Namespace, runner: Runner | None) -> int:
    try:
        from uc.gui import run_gui
    except ImportError as exc:
        print(
            f"error: the GUI requires tkinter, which is unavailable here ({exc}). "
            "On Debian/Ubuntu: sudo apt install python3-tk. Use the CLI instead.",
            file=sys.stderr,
        )
        return 1
    return run_gui()


def cmd_capabilities(args: argparse.Namespace, runner: Runner | None) -> int:
    matrix = _load_matrix(args)
    print(json.dumps(build_capabilities(matrix), ensure_ascii=False))
    return 0


def cmd_mcp(args: argparse.Namespace, runner: Runner | None) -> int:
    from uc.mcp import run_mcp

    matrix = _load_matrix(args)
    return run_mcp(matrix)


def cmd_list(args: argparse.Namespace, runner: Runner | None) -> int:
    matrix = _load_matrix(args)
    entries = matrix.all_conversions()
    if args.from_ext:
        entries = [c for c in entries if c.source_ext == normalize_ext(args.from_ext)]
    if args.to_ext:
        entries = [c for c in entries if c.target_ext == normalize_ext(args.to_ext)]
    if args.json:
        payload = {
            "count": len(entries),
            "conversions": [
                {
                    "from": c.source_ext,
                    "to": c.target_ext,
                    "backend": c.backend_name,
                    "lossy": c.lossy,
                    "note": c.note,
                }
                for c in entries
            ],
        }
        print(json.dumps(payload, ensure_ascii=False))
    elif not entries:
        print("No conversions match the filters.")
    else:
        print(f"{'FROM':<8} {'TO':<8} {'BACKEND':<14} {'LOSSY':<6} NOTE")
        for c in entries:
            print(
                f"{c.source_ext:<8} {c.target_ext:<8} {c.backend_name:<14} "
                f"{_LOSSY_LABELS[c.lossy]:<6} {c.note}"
            )
    return 0


def cmd_tools(args: argparse.Namespace, runner: Runner | None) -> int:
    matrix = _load_matrix(args)
    payload: dict[str, object] = {}
    lines: list[str] = []
    for name, backend in sorted(matrix.backends.items()):
        binary = backend.find_binary()
        available = binary is not None
        payload[name] = {
            "label": backend.label,
            "available": available,
            "binary": binary,
            "install": backend.install,
        }
        status = "available" if available else "NOT FOUND"
        lines.append(f"{backend.label:<16} {status:<10} {binary or backend.install}")
    if args.json:
        print(json.dumps({"backends": payload}, ensure_ascii=False))
    else:
        print("\n".join(lines))
    return 0


def cmd_version(args: argparse.Namespace, runner: Runner | None) -> int:
    if args.json:
        print(json.dumps({"version": __version__}))
    else:
        print(f"universal-converter {__version__}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="uc",
        description="Universal Converter — convert files using your installed tools.",
    )
    parser.add_argument("--version", action="version", version=f"universal-converter {__version__}")
    # No subcommand (e.g. double-clicking the frozen exe) launches the GUI;
    # a given command's subparser overrides `func`.
    parser.set_defaults(func=cmd_gui)
    sub = parser.add_subparsers(dest="command", required=False)

    p_convert = sub.add_parser("convert", help="convert one file")
    p_convert.add_argument("input", help="source file path")
    p_convert.add_argument("output", help="target file path (extension selects the format)")
    p_convert.add_argument(
        "--mode",
        choices=MODES,
        default="speed",
        help="conversion focus: 'speed' (fastest path, remux first) or "
        "'lossless' (warn on lossy targets). Default: speed",
    )
    p_convert.add_argument(
        "--best-effort",
        action="store_true",
        help="if no predefined conversion exists, attempt a generic one via the "
        "source format's tool family (warns; results may be imperfect)",
    )
    p_convert.add_argument(
        "--no-native",
        action="store_true",
        help="disable built-in fallback conversions; require an external backend "
        "even when only the basic built-in conversion would work",
    )
    p_convert.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="answer yes to the offer to install a missing backend without prompting",
    )
    p_convert.add_argument(
        "--no-install",
        action="store_true",
        help="never offer to install a missing backend; fail with an error instead",
    )
    p_convert.add_argument("--matrix", help="path to a custom conversion matrix JSON file")
    p_convert.add_argument(
        "--dry-run", action="store_true", help="show the command without running it"
    )
    p_convert.add_argument("--json", action="store_true", help="machine-readable output")
    p_convert.set_defaults(func=cmd_convert)

    p_install = sub.add_parser(
        "install", help="install a missing conversion backend via the system package manager"
    )
    p_install.add_argument("backend", help="backend name (see: uc tools)")
    p_install.add_argument("--matrix", help="path to a custom conversion matrix JSON file")
    p_install.set_defaults(func=cmd_install)

    p_gui = sub.add_parser("gui", help="launch the graphical interface")
    p_gui.set_defaults(func=cmd_gui)

    p_capabilities = sub.add_parser(
        "capabilities",
        help="print a machine-readable capabilities document (for agents/scripts)",
    )
    p_capabilities.add_argument("--matrix", help="path to a custom conversion matrix JSON file")
    p_capabilities.set_defaults(func=cmd_capabilities)

    p_mcp = sub.add_parser(
        "mcp",
        help="run a Model Context Protocol (MCP) server over stdio for AI agents",
    )
    p_mcp.add_argument("--matrix", help="path to a custom conversion matrix JSON file")
    p_mcp.set_defaults(func=cmd_mcp)

    p_list = sub.add_parser("list", help="list available conversions")
    p_list.add_argument("--from", dest="from_ext", help="filter by source extension")
    p_list.add_argument("--to", dest="to_ext", help="filter by target extension")
    p_list.add_argument("--matrix", help="path to a custom conversion matrix JSON file")
    p_list.add_argument("--json", action="store_true", help="machine-readable output")
    p_list.set_defaults(func=cmd_list)

    p_tools = sub.add_parser("tools", help="show which conversion backends are installed")
    p_tools.add_argument("--matrix", help="path to a custom conversion matrix JSON file")
    p_tools.add_argument("--json", action="store_true", help="machine-readable output")
    p_tools.set_defaults(func=cmd_tools)

    p_version = sub.add_parser("version", help="show version")
    p_version.add_argument("--json", action="store_true", help="machine-readable output")
    p_version.set_defaults(func=cmd_version)

    return parser


def main(argv: list[str] | None = None, *, runner: Runner | None = None) -> int:
    """CLI entry point. Returns the process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result: int = args.func(args, runner)
    except UCError as exc:
        if getattr(args, "json", False):
            print(
                json.dumps(
                    {"ok": False, "error": str(exc), "type": type(exc).__name__},
                    ensure_ascii=False,
                )
            )
        else:
            print(f"error: {exc}", file=sys.stderr)
        return exc.exit_code
    return result


if __name__ == "__main__":
    raise SystemExit(main())
