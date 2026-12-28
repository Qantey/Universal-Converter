# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0] - 2026-12-28

### Added

- Tkinter GUI (`uc gui`) with a dark grey + orange theme: source/target
  folder pickers, multi-select file list, target format dropdown, and a
  Speed/Lossless focus switch.
- Conversion modes: `speed` (FFmpeg stream-copy remux tried first, falls
  back to the matrix command) and `lossless` (warns on lossy targets).
- Best-effort conversions for pairs missing from the matrix, driven by
  format "families" in the matrix JSON (image/audio/video/document).
  Unknown conversions warn the user but are never silently blocked.
- `uc install <backend>`: installs a missing backend via winget/brew/apt
  (the only runtime feature that needs internet; explicitly confirmed in
  the GUI).
- Self-contained/offline support: backends are detected in a portable
  `tools/` directory next to the app (or `UC_TOOLS_DIR`) before system
  PATH, so a bundle with the binaries included works fully offline.
- Per-backend installer commands and speed-remux templates in the matrix
  JSON; backend detection now verifies binaries by identity (guards the
  Windows NTFS `convert.exe` collision).

### Changed

- `uc convert` gained `--mode` and `--best-effort` flags; results carry
  `warnings` in `--json` output.

## [0.1.0] - 2026-12-28

### Added

- Initial scaffold: `uc` CLI with `convert`, `list`, `tools`, `version` commands.
- Data-driven conversion matrix (`src/uc/data/conversions.json`) with ~80
  conversions across FFmpeg, ImageMagick, Pandoc, LibreOffice and Calibre
  backends.
- Engine with dry-run mode, timeout handling, `--json` machine-readable output.
- Test suite (pytest), ruff lint/format, mypy strict type checking.
- GitHub Actions CI (Windows/macOS/Linux x Python 3.11-3.13) and release
  workflow (PyInstaller one-file binaries on `v*` tags).
- MIT license.