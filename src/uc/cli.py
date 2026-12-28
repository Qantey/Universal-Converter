"""Command-line interface for Universal Converter."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from uc import __version__
from uc.engine import Engine, Runner
from uc.errors import InputNotFound, UCError
from uc.matrix import Matrix, load_default_matrix, load_matrix, normalize_ext

_LOSSY_LABELS = {True: "yes", False: "no", None: "~"}


def _load_matrix(args: argparse.Namespace) -> Matrix:
    path = getattr(args, "matrix", None) or os.environ.get("UC_MATRIX")
    if path:
        return load_matrix(Path(path))
    return load_default_matrix()


def cmd_convert(args: argparse.Namespace, runner: Runner | None) -> int:
    engine = Engine(_load_matrix(args), runner=runner)
    source = Path(args.input)
    target = Path(args.output)
    if not source.exists():
        raise InputNotFound(f"input file not found: {source}")
    result = engine.convert(source, target, dry_run=args.dry_run)
    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False))
    elif args.dry_run:
        print("Would run:", " ".join(result.command or []))
    else:
        print(
            f"Converted {source} -> {target} "
            f"({result.source_ext} -> {result.target_ext} "
            f"via {result.backend}, {result.duration_ms} ms)"
        )
    return 0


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
    sub = parser.add_subparsers(dest="command", required=True)

    p_convert = sub.add_parser("convert", help="convert one file")
    p_convert.add_argument("input", help="source file path")
    p_convert.add_argument("output", help="target file path (extension selects the format)")
    p_convert.add_argument("--matrix", help="path to a custom conversion matrix JSON file")
    p_convert.add_argument(
        "--dry-run", action="store_true", help="show the command without running it"
    )
    p_convert.add_argument("--json", action="store_true", help="machine-readable output")
    p_convert.set_defaults(func=cmd_convert)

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
