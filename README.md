# Universal Converter

Cross-platform file converter for **Windows, macOS and Linux**. Conversions
are defined in a data-driven matrix (JSON), not hardcoded — adding support
for a new format pair is usually a data edit, not a code change.

**Status:** v1.1.0. Headless-first CLI plus an optional Tkinter GUI
(dark grey + orange). Built-in converters handle common text/data/office
jobs with **zero installs**, and Pillow (a core dependency) covers raster
images (jpg/png/gif/webp/tiff/bmp/…); external tools (FFmpeg, ImageMagick,
Pandoc, …) are used when present and offered for install when missing. The
only network use is an explicit, confirmed install.

![CI](https://github.com/Qantey/Universal-Converter/actions/workflows/ci.yml/badge.svg)
![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)
![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)

## How it works

`uc` orchestrates best-of-breed open source tools that you already trust:

| Backend | Used for | Install (Windows / macOS / Linux) |
|---------|----------|-----------------------------------|
| [FFmpeg](https://ffmpeg.org) | video, audio | `winget install Gyan.FFmpeg` / `brew install ffmpeg` / `apt install ffmpeg` |
| [ImageMagick](https://imagemagick.org) | images | `winget install ImageMagick.ImageMagick` / `brew install imagemagick` / `apt install imagemagick` |
| [Pandoc](https://pandoc.org) | documents (md, docx, html, tex) | `winget install JohnMacFarlane.Pandoc` / `brew install pandoc` / `apt install pandoc` |
| [LibreOffice](https://libreoffice.org) | office docs (docx, odt, xlsx, pptx) | `winget install TheDocumentFoundation.LibreOffice` / `brew install --cask libreoffice` / `apt install libreoffice` |
| [Calibre](https://calibre-ebook.com) | e-books (epub, mobi) | `winget install Calibre.Calibre` / `brew install --cask calibre` / `apt install calibre` |

Run `uc tools` to see what is detected on your machine. When a backend is
missing, conversions fall back to the built-in converters below where
possible; otherwise `uc convert` offers to install the tool right away (it
asks first), and declining leaves you with a clear error and per-OS install
hints.

Backends are detected in this order: a portable `tools/` folder next to
the app (or `UC_TOOLS_DIR`), then the system PATH. Drop the tool binaries
into `tools/` and the app is **fully self-contained and offline** — no
system install needed.

### Built-in fallbacks (no tools required)

Even with **no external tools installed**, `uc` still converts common jobs
via two built-in layers that run automatically when a backend is missing or
a pair isn't in the matrix:

- **stdlib converters** (`native.py`) — plain text (txt/md/html), data
  (csv/json/tsv/xml), and basic office (xlsx→csv, docx→txt/md/html,
  pptx→txt, csv→xlsx, txt→docx, png↔bmp).
- **Pillow image converters** (`imaging.py`; Pillow is a core dependency) —
  raster images convert between jpg/jpeg, png, gif, webp, tif/tiff, bmp,
  ico, tga, ppm even without ImageMagick.

These are slower than a dedicated tool but mean something always works
offline. `uc convert --no-native` forces the external-tool path (disables
both layers). svg/pdf/avif/heic and all video/audio still need ImageMagick
or FFmpeg.

## GUI

```sh
uc gui
```

Double-clicking the Windows exe — or running `uc` with no subcommand —
opens this same GUI.

A Tkinter window (dark grey + orange, with the app icon) featuring:

- **Source** — browse a folder, add individual files, or **drag & drop files
  right onto the list** (drag & drop uses the optional `tkinterdnd2`
  package; it is bundled in the release exes. For source installs:
  `pip install ".[dnd]"`. Without it, Browse/Add still work.)
- **Target location** — where converted files are written (defaults to next to sources)
- **Target format** — dropdown of valid targets for the selected files; you can
  also type any extension
- **Focus** — *Speed* (tries lossless stream-copy remux first, fastest path) or
  *Lossless* (warns when a target format is lossy)
- **Backend tools** — auto-scanned on startup; missing backends offer an
  *Install…* button (asks first; installation is the only step that uses
  the internet)
- **Log** — per-file results, warnings, and errors

Unrecognized conversions (e.g. `jpg → xyz`) are **never silently blocked**:
the GUI lists them and asks whether to attempt them best-effort via the
source format's tool family. The CLI equivalent is `--best-effort`.

When a batch needs a tool that isn't installed and isn't covered by a
built-in converter, the GUI offers to install it first and then continues
the batch automatically; declining still converts everything else.

Requires tkinter (bundled with Python on Windows/macOS; on Debian/Ubuntu:
`sudo apt install python3-tk`). The CLI works without it.

## Usage

```sh
uc convert photo.jpg photo.png          # convert a file
uc convert video.mp4 audio.mp3          # extract/convert audio
uc convert report.docx report.pdf       # office docs via LibreOffice
uc convert notes.md notes.html          # documents via Pandoc

uc convert a.mp4 a.mkv --mode speed     # fastest path (remux first) — default
uc convert a.wav a.mp3 --mode lossless  # warns: mp3 target is lossy
uc convert a.jpg a.webp --best-effort   # try even if not in the matrix
uc convert a.jpg a.webp --dry-run       # show the command, don't run it
uc convert a.jpg a.png --json           # machine-readable output
uc list --from jpg                      # what can jpg become?
uc list --to pdf --json                 # everything that can become pdf
uc tools                                # which backends are installed
uc install ffmpeg                       # install a missing backend (winget/brew/apt)
uc convert a.mkv a.mp4 -y               # if a tool is missing: install it without asking
uc convert a.mkv a.mp4 --no-install     # never offer to install; fail with a hint
```

When a conversion needs a tool that isn't installed and no built-in
fallback covers it, `uc convert` offers to install it first and then
retries — the prompt goes to stderr, so `--json` output stays clean.
`-y/--yes` skips the prompt (scripts, agents); `--no-install` disables the
offer entirely. In non-interactive contexts (pipes, CI) nothing is ever
installed automatically.

Modes:

- **speed** — for FFmpeg conversions, a stream copy (`-c copy`, no re-encode)
  is attempted first and the normal command is used as a fallback when the
  codecs aren't copy-compatible. This is the fastest possible path.
- **lossless** — avoids silent quality loss: lossy targets (mp3, jpg, …)
  produce explicit warnings while still converting.

Exit codes: `0` success, `1` conversion/input problem, `2` backend not
installed, `3` conversion failed, `4` matrix error.

## AI agent integration

The app is designed to be consumed by AI agents, not just humans:

**MCP server** — `uc mcp` runs a Model Context Protocol server over stdio
(newline-delimited JSON-RPC 2.0). Any MCP-capable agent gets four tools:
`convert`, `list_conversions`, `check_tools`, `capabilities`. Client
config (Claude Desktop, Kilo, etc.):

```json
{
  "mcpServers": {
    "universal-converter": {
      "command": "uc",
      "args": ["mcp"]
    }
  }
}
```

**One-shot discovery** — `uc capabilities` prints a single JSON document
with version, modes, exit codes, backend availability + install commands,
format families, and the complete conversion matrix. Ideal for an agent
deciding what it can do on this machine.

**Scriptable everywhere** — every data-emitting command supports `--json`;
exit codes are stable; conversions are pure data (JSON matrix), so agents
can extend the app by editing data instead of code.

`llms.txt` in the repo root gives LLMs a compact overview, and
`.kilo/command/` ships agent workflows (`add-conversion`, `verify`).

Note: installing a missing backend is deliberately *not* an MCP tool —
it requires human confirmation outside the agent loop. `uc install` and
the GUI button always ask first; `uc convert` offers an install with a
y/N prompt (`-y` auto-confirms, `--no-install` disables the offer), but
the MCP `convert` tool never installs anything.

## Install

From source (requires Python 3.10+):

```sh
git clone https://github.com/Qantey/Universal-Converter.git
cd Universal-Converter
python -m pip install .
```

Or grab a prebuilt binary from the
[Releases](https://github.com/Qantey/Universal-Converter/releases) page
(Windows x64, macOS arm64, Linux x86_64 — built on `v*` tags).

## The conversion matrix

`src/uc/data/conversions.json` is the single source of truth. Each entry
looks like:

```json
{
  "from": "mp4",
  "to": "mkv",
  "backend": "ffmpeg",
  "args": ["-y", "-i", "{input}", "-c", "copy", "{output}"],
  "lossy": false,
  "note": "container remux, no re-encode"
}
```

Placeholders: `{input}`, `{output}`, `{outdir}`, `{target_ext}`.
`lossy` is `true`/`false`/`null` (null = approximate/degrades).

You can override the bundled matrix with `--matrix path.json` or the
`UC_MATRIX` environment variable — useful for experimenting without
reinstalling.

## Development

```sh
python -m venv .venv
.venv\Scripts\activate        # Windows (or: source .venv/bin/activate)
python -m pip install -e ".[dev]"

pytest                        # tests
ruff check .                   # lint
ruff format .                   # format
mypy                            # type check (strict)
```

See [AGENTS.md](AGENTS.md) for architecture notes and conventions.

## Roadmap

- CLI batch mode (convert a whole folder from the command line)
- More backends: 7-Zip (archives), tesseract (OCR), ghostscript
- Magic-byte format detection instead of extension-only
- Per-conversion quality/codec presets
- Bundled portable tool packs for a zero-install distribution

## License

[MIT](LICENSE)