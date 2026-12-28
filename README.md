# Universal Converter

Cross-platform file converter for **Windows, macOS and Linux**. Conversions
are defined in a data-driven matrix (JSON), not hardcoded — adding support
for a new format pair is usually a data edit, not a code change.

**Status:** early scaffold (v0.1.0). The CLI works today; batch mode, a GUI
and more backends are on the roadmap.

![CI](https://github.com/Qantey/Universal-Converter/actions/workflows/ci.yml/badge.svg)

## How it works

`uc` orchestrates best-of-breed open source tools that you already trust:

| Backend | Used for | Install (Windows / macOS / Linux) |
|---------|----------|-----------------------------------|
| [FFmpeg](https://ffmpeg.org) | video, audio | `winget install Gyan.FFmpeg` / `brew install ffmpeg` / `apt install ffmpeg` |
| [ImageMagick](https://imagemagick.org) | images | `winget install ImageMagick.ImageMagick` / `brew install imagemagick` / `apt install imagemagick` |
| [Pandoc](https://pandoc.org) | documents (md, docx, html, tex) | `winget install JohnMacFarlane.Pandoc` / `brew install pandoc` / `apt install pandoc` |
| [LibreOffice](https://libreoffice.org) | office docs (docx, odt, xlsx, pptx) | `winget install TheDocumentFoundation.LibreOffice` / `brew install --cask libreoffice` / `apt install libreoffice` |
| [Calibre](https://calibre-ebook.com) | e-books (epub, mobi) | `winget install Calibre.Calibre` / `brew install --cask calibre` / `apt install calibre` |

Run `uc tools` to see what is detected on your machine. Conversions whose
backend is missing report a clear error with per-OS install hints.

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

## Usage

```sh
uc convert photo.jpg photo.png          # convert a file
uc convert video.mp4 audio.mp3          # extract/convert audio
uc convert report.docx report.pdf       # office docs via LibreOffice
uc convert notes.md notes.html          # documents via Pandoc

uc convert a.jpg a.webp --dry-run       # show the command, don't run it
uc convert a.jpg a.png --json           # machine-readable output
uc list --from jpg                      # what can jpg become?
uc list --to pdf --json                 # everything that can become pdf
uc tools                                # which backends are installed
```

Exit codes: `0` success, `1` conversion/input problem, `2` backend not
installed, `3` conversion failed, `4` matrix error.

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

- Batch mode (convert a whole folder)
- GUI ( Tkinter or web UI) — same engine underneath
- More backends: 7-Zip (archives), tesseract (OCR), ghostscript
- Magic-byte format detection instead of extension-only
- Per-conversion quality/codec presets

## License

[MIT](LICENSE)