# Security Policy

## Reporting a Vulnerability

Universal Converter orchestrates third-party tools (FFmpeg, ImageMagick,
Pandoc, LibreOffice, Calibre) and can install them via the system package
manager. If you find a security issue — for example in how `uc` invokes
those tools, the `uc install` / GUI install flow, or the MCP server —
please report it privately rather than opening a public issue:

Use GitHub's private vulnerability reporting for this repository
(**Security tab → "Report a vulnerability"**), or contact the maintainer
directly. We aim to acknowledge reports promptly and ship fixes for
confirmed issues.

## Threat-model notes

- **Offline-first.** The app only uses the network for an explicit,
  user-confirmed backend install (`uc install` or the GUI install button).
- **Local data.** Conversions are driven by a bundled JSON matrix; no
  conversion data or file contents leave your machine.
- **External tools.** `uc` shells out to the backends you install, so keep
  them current via your package manager.