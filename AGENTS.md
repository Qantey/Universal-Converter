# AGENTS.md — Universal Converter

Guidance for AI coding agents (and humans) working in this repo.

## What this is

A cross-platform (Windows/macOS/Linux) file converter. The CLI (`uc`)
orchestrates external tools (FFmpeg, ImageMagick, Pandoc, LibreOffice,
Calibre). **Conversions are data, not code**: `src/uc/data/conversions.json`
is the single source of truth.

## Setup (one command block)

```sh
python -m venv .venv
.venv\Scripts\activate        # Windows; use: source .venv/bin/activate elsewhere
python -m pip install -e ".[dev]"
```

Requires Python >= 3.10. No runtime dependencies (stdlib only).

## Run / Test / Lint / Typecheck

```sh
uc convert in.jpg out.png       # or: python -m uc ...
pytest                          # tests (must pass)
ruff check .                    # lint (must pass)
ruff format --check .           # format check; fix with: ruff format .
mypy                            # strict type check (must pass)
```

All four must pass before considering work done. CI runs the same on
Windows/macOS/Linux x Python 3.11-3.13.

## Architecture

```
src/uc/
├── cli.py        argparse CLI: convert / list / tools / version; --json output
├── engine.py     resolves (from,to) -> matrix entry -> backend -> command -> run
├── matrix.py     loads/validates/queries conversions.json
├── backends.py   Backend dataclass; finds binaries via shutil.which
├── errors.py     UCError hierarchy with exit codes (0-4)
└── data/conversions.json   THE conversion matrix (edit this, usually not code)
```

- Adding a conversion: **edit the JSON only**.
- Adding a backend: JSON `backends` entry; only touch `backends.py` if a
  new detection rule is needed.
- The engine is backend-agnostic; arg templates support `{input}`,
  `{output}`, `{outdir}`, `{target_ext}`.
- Backends whose template contains `{outdir}` (LibreOffice) write
  `<outdir>/<input stem>.<target_ext>`; the engine moves it to the target
  path when stems differ. Keep that contract if you add similar backends.

## Conventions

- Type hints everywhere; mypy strict must stay clean.
- ruff formatting (line length 100).
- Exit codes: 0 ok, 1 not found/invalid input, 2 backend unavailable,
  3 conversion failed, 4 matrix error. Keep them stable.
- Every user-facing command supports `--json` where it emits data.
- Cross-platform path handling: always `pathlib.Path`, never string
  splitting or hardcoded `/` or `\`. Tests run on all three OSes.
- Never hardcode conversions in Python — edit the matrix JSON.
- `research/` and `downloads/` are local-only (gitignored). Never commit
  them; do not move their contents into the repo.

## Tests

- `tests/conftest.py` defines a test matrix that uses the real Python
  interpreter as a backend (cross-platform, no subprocess mocking needed).
- Engine tests exercise real command execution; CLI tests cover --json
  success/error paths and exit codes.
- When adding matrix entries, add/extend a test only if behavior changes;
  matrix validation tests cover structure automatically.

## Gotchas

- **ImageMagick on Windows**: `convert` is also a Windows system tool
  (NTFS). The binaries list tries `magick` first — keep that order. As a
  second guard, backends can declare a `verify` block in the matrix JSON
  (`{"args": [...], "contains": "..."}`); a candidate binary is only
  accepted if running it prints the expected string. ImageMagick uses
  this to reject System32's convert.exe.
- **LibreOffice headless** fails if another LO instance holds the user
  profile lock; a unique `-env:UserInstallation` profile can be added to
  the args template if this becomes a problem.
- **Delegate-dependent conversions** (heic, avif, svg, pdf via
  ImageMagick) fail with tool-specific errors when delegates are missing;
  surface the tool's stderr tail (already done via ConversionFailed).
- **Extension collisions** (.abc Alembic vs ABC notation, .dat): detect by
  magic bytes, not extension — future work, do not assume extensions are
  unambiguous.
- **Version** lives in `src/uc/__init__.py` and `pyproject.toml`; keep in
  sync manually.
- Release workflow builds PyInstaller one-file binaries with the matrix
  bundled via `--add-data ... uc/data`; if you move the data file, update
  `.github/workflows/release.yml` too.

## CI / Releases

- `.github/workflows/ci.yml`: ruff + mypy + pytest on 3 OSes x 3 Pythons.
- `.github/workflows/release.yml`: on `v*` tags, builds one-file binaries
  (Windows x64, macOS arm64, Linux x86_64) and attaches them to a GitHub
  Release. Initial version — expect to tweak when cutting the first tag.