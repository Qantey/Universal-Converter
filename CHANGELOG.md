# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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